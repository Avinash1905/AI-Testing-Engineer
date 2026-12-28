"""Multi-step integration flow test scaffolder with dependency and teardown orchestration."""

from __future__ import annotations

import re
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence

_IDENT_RE = re.compile(r"[^a-zA-Z0-9_]+")


def _ident(name: str) -> str:
    cleaned = _IDENT_RE.sub("_", name).strip("_").lower()
    return cleaned if cleaned and not cleaned[0].isdigit() else f"step_{cleaned or 'item'}"


@dataclass(frozen=True, slots=True)
class FlowStep:
    """Single step in an end-to-end integration test workflow."""

    step_id: str
    action: str
    depends_on: tuple[str, ...] = ()
    inputs: Mapping[str, Any] = field(default_factory=dict)
    extract: Mapping[str, str] = field(default_factory=dict)
    assertions: tuple[str, ...] = ()
    teardown_action: str | None = None
    timeout_seconds: float = 30.0


@dataclass(frozen=True, slots=True)
class IntegrationFlow:
    """Named collection of interdependent integration steps."""

    name: str
    description: str
    steps: tuple[FlowStep, ...]
    tags: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class StepExecutionResult:
    """Outcome recorded for a single executed flow step."""

    step_id: str
    passed: bool
    duration_ms: float
    outputs: Mapping[str, Any] = field(default_factory=dict)
    error: str | None = None


@dataclass(frozen=True, slots=True)
class FlowRunReport:
    """Aggregate report produced by executing an integration flow."""

    flow_name: str
    passed: bool
    step_results: tuple[StepExecutionResult, ...]
    teardown_errors: tuple[str, ...] = ()
    context: Mapping[str, Any] = field(default_factory=dict)

    @property
    def total_duration_ms(self) -> float:
        return round(sum(r.duration_ms for r in self.step_results), 3)


StepHandler = Callable[[FlowStep, dict[str, Any]], Mapping[str, Any] | None]


class IntegrationFlowScaffolder:
    """Validates, orders, executes, and scaffolds multi-step integration tests."""

    def order_steps(self, flow: IntegrationFlow) -> list[FlowStep]:
        """Topologically sort flow steps, raising ``ValueError`` on cycles or missing deps."""
        by_id = {step.step_id: step for step in flow.steps}
        if len(by_id) != len(flow.steps):
            raise ValueError(f"Flow '{flow.name}' contains duplicate step_id values")

        indegree: dict[str, int] = {sid: 0 for sid in by_id}
        dependents: dict[str, list[str]] = {sid: [] for sid in by_id}

        for step in flow.steps:
            for dep in step.depends_on:
                if dep not in by_id:
                    raise ValueError(f"Step '{step.step_id}' depends on unknown step '{dep}'")
                indegree[step.step_id] += 1
                dependents[dep].append(step.step_id)

        queue: deque[str] = deque(sorted(sid for sid, deg in indegree.items() if deg == 0))
        ordered: list[FlowStep] = []
        while queue:
            current = queue.popleft()
            ordered.append(by_id[current])
            for nxt in sorted(dependents[current]):
                indegree[nxt] -= 1
                if indegree[nxt] == 0:
                    queue.append(nxt)

        if len(ordered) != len(flow.steps):
            raise ValueError(f"Flow '{flow.name}' contains a dependency cycle")
        return ordered

    def run_flow(
        self,
        flow: IntegrationFlow,
        handlers: Mapping[str, StepHandler],
        *,
        initial_context: Mapping[str, Any] | None = None,
        stop_on_failure: bool = True,
    ) -> FlowRunReport:
        """Execute an ordered flow and run teardowns in reverse (LIFO) order."""
        ordered = self.order_steps(flow)
        context: dict[str, Any] = dict(initial_context or {})
        results: list[StepExecutionResult] = []
        teardowns: list[tuple[FlowStep, str]] = []
        flow_passed = True

        for step in ordered:
            handler = handlers.get(step.action)
            start = time.perf_counter()
            if handler is None:
                results.append(
                    StepExecutionResult(
                        step_id=step.step_id,
                        passed=False,
                        duration_ms=0.0,
                        error=f"Missing handler for action '{step.action}'",
                    )
                )
                flow_passed = False
                if stop_on_failure:
                    break
                continue

            try:
                resolved_inputs = self._resolve_templates(step.inputs, context)
                step_with_inputs = FlowStep(
                    step_id=step.step_id,
                    action=step.action,
                    depends_on=step.depends_on,
                    inputs=resolved_inputs,
                    extract=step.extract,
                    assertions=step.assertions,
                    teardown_action=step.teardown_action,
                    timeout_seconds=step.timeout_seconds,
                )
                raw_outputs = handler(step_with_inputs, context) or {}
                elapsed = round((time.perf_counter() - start) * 1000.0, 3)
                for ctx_key, out_key in step.extract.items():
                    if out_key not in raw_outputs:
                        raise KeyError(f"Step '{step.step_id}' output missing extracted key '{out_key}'")
                    context[ctx_key] = raw_outputs[out_key]
                if step.teardown_action:
                    teardowns.append((step_with_inputs, step.teardown_action))
                results.append(
                    StepExecutionResult(
                        step_id=step.step_id,
                        passed=True,
                        duration_ms=elapsed,
                        outputs=dict(raw_outputs),
                    )
                )
            except Exception as exc:  # noqa: BLE001
                elapsed = round((time.perf_counter() - start) * 1000.0, 3)
                results.append(
                    StepExecutionResult(
                        step_id=step.step_id,
                        passed=False,
                        duration_ms=elapsed,
                        error=f"{type(exc).__name__}: {exc}",
                    )
                )
                flow_passed = False
                if stop_on_failure:
                    break

        teardown_errors: list[str] = []
        for step, action_name in reversed(teardowns):
            teardown_fn = handlers.get(action_name)
            if teardown_fn is None:
                teardown_errors.append(f"Missing teardown handler '{action_name}' for '{step.step_id}'")
                continue
            try:
                teardown_fn(step, context)
            except Exception as exc:  # noqa: BLE001
                teardown_errors.append(f"Teardown '{step.step_id}' failed: {type(exc).__name__}: {exc}")

        if teardown_errors:
            flow_passed = False
        return FlowRunReport(
            flow_name=flow.name,
            passed=flow_passed,
            step_results=tuple(results),
            teardown_errors=tuple(teardown_errors),
            context=context,
        )

    def render_scaffold(self, flow: IntegrationFlow) -> str:
        """Render a clean pytest-style integration test scaffold for ``flow``."""
        ordered = self.order_steps(flow)
        fn_name = f"test_flow_{_ident(flow.name)}"
        lines = [
            f'"""Integration flow scaffold for {flow.name}."""',
            "",
            "from __future__ import annotations",
            "",
            "from typing import Any, Callable",
            "",
            "Runner = Callable[[str, dict[str, Any], dict[str, Any]], dict[str, Any]]",
            "",
            "",
            f"def {fn_name}(run_action: Runner) -> None:",
            f'    """{flow.description}"""',
            "    ctx: dict[str, Any] = {}",
            "    cleanups: list[tuple[str, dict[str, Any]]] = []",
            "    try:",
        ]
        for step in ordered:
            lines.append(f"        # Step: {step.step_id}")
            lines.append(f"        out_{_ident(step.step_id)} = run_action({step.action!r}, {dict(step.inputs)!r}, ctx)")
            for ctx_key, out_key in step.extract.items():
                lines.append(f"        ctx[{ctx_key!r}] = out_{_ident(step.step_id)}[{out_key!r}]")
            for assertion in step.assertions:
                lines.append(f"        assert {assertion}")
            if step.teardown_action:
                lines.append(f"        cleanups.append(({step.teardown_action!r}, dict(out_{_ident(step.step_id)})))")
        lines.extend(
            [
                "    finally:",
                "        for action, payload in reversed(cleanups):",
                "            run_action(action, payload, ctx)",
                "",
            ]
        )
        return "\n".join(lines)

    @staticmethod
    def _resolve_templates(inputs: Mapping[str, Any], context: Mapping[str, Any]) -> dict[str, Any]:
        resolved: dict[str, Any] = {}
        for key, value in inputs.items():
            if isinstance(value, str) and value.startswith("${") and value.endswith("}"):
                ctx_key = value[2:-1]
                if ctx_key not in context:
                    raise KeyError(f"Missing flow context variable '{ctx_key}'")
                resolved[key] = context[ctx_key]
            else:
                resolved[key] = value
        return resolved
