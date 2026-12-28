"""Core runner protocol, result models, lifecycle hooks, and suite orchestration."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Iterable, Mapping, Protocol, Sequence, runtime_checkable


class ExecutionStatus(str, Enum):
    """Terminal status produced when executing a single test case."""

    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"
    SKIPPED = "skipped"
    TIMEOUT = "timeout"
    XFAILED = "xfailed"
    XPASSED = "xpassed"

    @property
    def is_failure(self) -> bool:
        """Return True if the status represents an unsuccessful test outcome."""
        return self in {
            ExecutionStatus.FAILED,
            ExecutionStatus.ERROR,
            ExecutionStatus.TIMEOUT,
            ExecutionStatus.XPASSED,
        }


@dataclass(frozen=True, slots=True)
class TestCaseSpec:
    """Declarative specification for an executable test case.

    Attributes:
        node_id: Unique test identifier (e.g. ``tests/test_api.py::test_login``).
        command: Optional command tokens executed by subprocess-backed runners.
        timeout_seconds: Maximum wall-clock duration allowed for execution.
        tags: Classification labels such as ``unit``, ``integration``, or ``slow``.
        env: Extra environment variables merged into the execution environment.
        expected_duration_ms: Historical duration estimate used for sharding.
        metadata: Arbitrary structured metadata passed to hooks and reporters.
    """

    node_id: str
    command: tuple[str, ...] = ()
    timeout_seconds: float = 60.0
    tags: frozenset[str] = field(default_factory=frozenset)
    env: Mapping[str, str] = field(default_factory=dict)
    expected_duration_ms: float = 100.0
    metadata: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.node_id.strip():
            raise ValueError("node_id must be a non-empty string")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if self.expected_duration_ms < 0:
            raise ValueError("expected_duration_ms cannot be negative")


@dataclass(frozen=True, slots=True)
class TestResult:
    """Immutable outcome produced by a :class:`TestRunner`."""

    node_id: str
    status: ExecutionStatus
    duration_ms: float
    stdout: str = ""
    stderr: str = ""
    error_message: str | None = None
    exit_code: int | None = None
    attempt: int = 1
    metadata: Mapping[str, object] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        """Return True if the outcome counts as passing."""
        return self.status in {
            ExecutionStatus.PASSED,
            ExecutionStatus.SKIPPED,
            ExecutionStatus.XFAILED,
        }


@dataclass(frozen=True, slots=True)
class SuiteSummary:
    """Aggregated statistics across a completed suite execution."""

    results: tuple[TestResult, ...]
    total_duration_ms: float

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def passed_count(self) -> int:
        return sum(1 for r in self.results if r.status == ExecutionStatus.PASSED)

    @property
    def failed_count(self) -> int:
        return sum(1 for r in self.results if r.status == ExecutionStatus.FAILED)

    @property
    def error_count(self) -> int:
        return sum(1 for r in self.results if r.status == ExecutionStatus.ERROR)

    @property
    def skipped_count(self) -> int:
        return sum(1 for r in self.results if r.status == ExecutionStatus.SKIPPED)

    @property
    def timeout_count(self) -> int:
        return sum(1 for r in self.results if r.status == ExecutionStatus.TIMEOUT)

    @property
    def success(self) -> bool:
        """Return True when no test failed, errored, timed out, or xpassed."""
        return not any(r.status.is_failure for r in self.results)

    @property
    def pass_rate(self) -> float:
        """Return pass ratio in ``[0.0, 1.0]`` excluding skipped tests."""
        executed = [r for r in self.results if r.status != ExecutionStatus.SKIPPED]
        if not executed:
            return 1.0
        return sum(1 for r in executed if r.passed) / len(executed)

    def failed_ids(self) -> tuple[str, ...]:
        """Return node IDs of all failing tests in execution order."""
        return tuple(r.node_id for r in self.results if r.status.is_failure)


@dataclass(frozen=True, slots=True)
class ExecutionEvent:
    """Lifecycle event emitted by :class:`SuiteOrchestrator`."""

    phase: str
    node_id: str | None = None
    result: TestResult | None = None
    timestamp_monotonic: float = field(default_factory=time.monotonic)


@runtime_checkable
class TestRunner(Protocol):
    """Protocol implemented by concrete test runners."""

    def run_test(self, spec: TestCaseSpec) -> TestResult:
        """Execute a single test specification and return its result."""


@runtime_checkable
class ExecutionHook(Protocol):
    """Observer notified on suite and per-test execution lifecycle events."""

    def on_event(self, event: ExecutionEvent) -> None:
        """Handle an emitted execution lifecycle event."""


class CallableRunner:
    """Adapter turning a Python callable mapping into a :class:`TestRunner`."""

    def __init__(self, handlers: Mapping[str, Callable[[], None]]) -> None:
        self._handlers = dict(handlers)

    def run_test(self, spec: TestCaseSpec) -> TestResult:
        """Invoke the callable registered for ``spec.node_id``."""
        handler = self._handlers.get(spec.node_id)
        if handler is None:
            return TestResult(
                node_id=spec.node_id,
                status=ExecutionStatus.ERROR,
                duration_ms=0.0,
                error_message=f"No handler registered for {spec.node_id}",
            )
        start = time.perf_counter()
        try:
            handler()
        except AssertionError as exc:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            return TestResult(
                node_id=spec.node_id,
                status=ExecutionStatus.FAILED,
                duration_ms=elapsed_ms,
                error_message=str(exc) or "Assertion failed",
            )
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            return TestResult(
                node_id=spec.node_id,
                status=ExecutionStatus.ERROR,
                duration_ms=elapsed_ms,
                error_message=f"{type(exc).__name__}: {exc}",
            )
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return TestResult(
            node_id=spec.node_id,
            status=ExecutionStatus.PASSED,
            duration_ms=elapsed_ms,
        )


class SuiteOrchestrator:
    """Coordinates sequential test suite runs with hooks and fail-fast support."""

    def __init__(
        self,
        runner: TestRunner,
        hooks: Sequence[ExecutionHook] = (),
        fail_fast: bool = False,
        max_failures: int | None = None,
    ) -> None:
        if max_failures is not None and max_failures < 1:
            raise ValueError("max_failures must be >= 1 when specified")
        self._runner = runner
        self._hooks = list(hooks)
        self._fail_fast = fail_fast
        self._max_failures = max_failures

    def add_hook(self, hook: ExecutionHook) -> None:
        """Register an additional lifecycle hook."""
        self._hooks.append(hook)

    def _emit(self, event: ExecutionEvent) -> None:
        for hook in self._hooks:
            hook.on_event(event)

    def run_suite(self, specs: Iterable[TestCaseSpec]) -> SuiteSummary:
        """Execute all provided test specs and return an aggregated summary."""
        suite_start = time.perf_counter()
        results: list[TestResult] = []
        failures = 0

        self._emit(ExecutionEvent(phase="suite_start"))
        for spec in specs:
            self._emit(ExecutionEvent(phase="test_start", node_id=spec.node_id))
            result = self._runner.run_test(spec)
            results.append(result)
            self._emit(
                ExecutionEvent(
                    phase="test_end",
                    node_id=spec.node_id,
                    result=result,
                )
            )
            if result.status.is_failure:
                failures += 1
                if self._fail_fast:
                    break
                if self._max_failures is not None and failures >= self._max_failures:
                    break

        total_ms = (time.perf_counter() - suite_start) * 1000.0
        self._emit(ExecutionEvent(phase="suite_end"))
        return SuiteSummary(results=tuple(results), total_duration_ms=total_ms)
