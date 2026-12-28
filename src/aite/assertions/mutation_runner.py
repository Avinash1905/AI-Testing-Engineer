"""Mutation execution harness and test-to-mutant kill tracker."""

from __future__ import annotations

import concurrent.futures
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Mapping, Sequence

from .mutators import Mutant


class MutantStatus(str, Enum):
    """Execution outcome classification for a single mutant."""

    KILLED = "killed"
    SURVIVED = "survived"
    TIMEOUT = "timeout"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class MutantOutcome:
    """Detailed result of running tests against one mutant."""

    mutant_id: str
    kind: str
    line: int
    description: str
    status: MutantStatus
    killed_by: tuple[str, ...] = ()
    duration_ms: float = 0.0
    error: str | None = None


@dataclass(frozen=True, slots=True)
class MutationRunReport:
    """Complete mutation testing report with kill matrix."""

    outcomes: tuple[MutantOutcome, ...]
    baseline_passed: bool
    kill_matrix: Mapping[str, tuple[str, ...]] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return len(self.outcomes)

    @property
    def killed_count(self) -> int:
        return sum(1 for o in self.outcomes if o.status is MutantStatus.KILLED)

    @property
    def survived_count(self) -> int:
        return sum(1 for o in self.outcomes if o.status is MutantStatus.SURVIVED)

    @property
    def score(self) -> float:
        denom = self.killed_count + self.survived_count
        return self.killed_count / denom if denom else 0.0


TestCallable = Callable[[dict[str, Any]], None]


class MutationRunner:
    """Compiles mutants in isolated namespaces and tracks which tests kill them."""

    def __init__(self, *, timeout_seconds: float = 2.0, stop_on_first_kill: bool = False) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.timeout_seconds = timeout_seconds
        self.stop_on_first_kill = stop_on_first_kill

    def run(
        self,
        baseline_source: str,
        mutants: Sequence[Mutant],
        tests: Mapping[str, TestCallable],
    ) -> MutationRunReport:
        """Verify baseline passes, then execute ``tests`` against each mutant."""
        base_ns = self._exec_module(baseline_source, "<baseline>")
        baseline_ok = all(self._invoke_test(fn, base_ns) == "pass" for fn in tests.values())
        if not baseline_ok:
            return MutationRunReport(outcomes=(), baseline_passed=False, kill_matrix={})

        outcomes: list[MutantOutcome] = []
        kill_matrix: dict[str, list[str]] = {name: [] for name in tests}

        for mutant in mutants:
            outcome = self._evaluate_mutant(mutant, tests)
            outcomes.append(outcome)
            for test_name in outcome.killed_by:
                kill_matrix[test_name].append(mutant.mutant_id)

        return MutationRunReport(
            outcomes=tuple(outcomes),
            baseline_passed=True,
            kill_matrix={k: tuple(v) for k, v in kill_matrix.items()},
        )

    def _evaluate_mutant(
        self,
        mutant: Mutant,
        tests: Mapping[str, TestCallable],
    ) -> MutantOutcome:
        start = time.perf_counter()
        try:
            namespace = self._exec_module(mutant.source, f"<{mutant.mutant_id}>")
        except Exception as exc:  # noqa: BLE001
            return MutantOutcome(
                mutant_id=mutant.mutant_id,
                kind=mutant.kind.value,
                line=mutant.line,
                description=mutant.description,
                status=MutantStatus.ERROR,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 3),
                error=f"{type(exc).__name__}: {exc}",
            )

        killed_by: list[str] = []
        timed_out = False
        for test_name, test_fn in tests.items():
            verdict = self._invoke_test(test_fn, namespace)
            if verdict == "timeout":
                timed_out = True
                killed_by.append(test_name)
                if self.stop_on_first_kill:
                    break
            elif verdict == "fail":
                killed_by.append(test_name)
                if self.stop_on_first_kill:
                    break

        elapsed = round((time.perf_counter() - start) * 1000.0, 3)
        if timed_out and len(killed_by) == 1:
            status = MutantStatus.TIMEOUT
        elif killed_by:
            status = MutantStatus.KILLED
        else:
            status = MutantStatus.SURVIVED

        return MutantOutcome(
            mutant_id=mutant.mutant_id,
            kind=mutant.kind.value,
            line=mutant.line,
            description=mutant.description,
            status=status,
            killed_by=tuple(killed_by),
            duration_ms=elapsed,
        )

    def _invoke_test(self, test_fn: TestCallable, namespace: dict[str, Any]) -> str:
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(test_fn, namespace)
            try:
                future.result(timeout=self.timeout_seconds)
                return "pass"
            except concurrent.futures.TimeoutError:
                return "timeout"
            except Exception:  # noqa: BLE001
                return "fail"

    @staticmethod
    def _exec_module(source: str, filename: str) -> dict[str, Any]:
        namespace: dict[str, Any] = {"__name__": filename}
        code = compile(source, filename, "exec")
        exec(code, namespace)  # noqa: S102
        return namespace
