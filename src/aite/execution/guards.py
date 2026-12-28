"""Timeout enforcement and resource budget monitoring for test execution."""

from __future__ import annotations

import threading
import time
import tracemalloc
from dataclasses import dataclass, field
from typing import Callable, TypeVar

from aite.execution.base import ExecutionStatus, TestCaseSpec, TestResult, TestRunner

T = TypeVar("T")


class GuardTimeoutError(TimeoutError):
    """Raised when a guarded callable exceeds its wall-clock deadline."""


@dataclass(frozen=True, slots=True)
class ResourceLimits:
    """Upper bounds enforced around a single test execution."""

    timeout_seconds: float | None = None
    max_memory_mb: float | None = None
    max_cpu_seconds: float | None = None
    warn_fraction: float = 0.85

    def __post_init__(self) -> None:
        if self.timeout_seconds is not None and self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if self.max_memory_mb is not None and self.max_memory_mb <= 0:
            raise ValueError("max_memory_mb must be positive")
        if self.max_cpu_seconds is not None and self.max_cpu_seconds <= 0:
            raise ValueError("max_cpu_seconds must be positive")
        if not 0.0 < self.warn_fraction <= 1.0:
            raise ValueError("warn_fraction must be in (0.0, 1.0]")


@dataclass(frozen=True, slots=True)
class ResourceViolation:
    """Represents a soft warning or hard budget breach."""

    metric: str
    observed: float
    limit: float
    severity: str  # "warning" | "error"

    @property
    def message(self) -> str:
        return (
            f"{self.severity.upper()}: {self.metric}={self.observed:.2f} "
            f"exceeded limit={self.limit:.2f}"
        )


@dataclass(frozen=True, slots=True)
class ResourceSnapshot:
    """Captured wall-clock, CPU, and Python heap measurements."""

    wall_seconds: float
    cpu_seconds: float
    peak_memory_mb: float
    violations: tuple[ResourceViolation, ...] = field(default_factory=tuple)

    @property
    def has_errors(self) -> bool:
        return any(v.severity == "error" for v in self.violations)

    def to_metadata(self) -> dict[str, object]:
        return {
            "wall_seconds": round(self.wall_seconds, 4),
            "cpu_seconds": round(self.cpu_seconds, 4),
            "peak_memory_mb": round(self.peak_memory_mb, 3),
            "violations": [v.message for v in self.violations],
        }


def run_with_timeout(func: Callable[[], T], timeout_seconds: float) -> T:
    """Run ``func`` in a daemon thread and raise :class:`GuardTimeoutError` on expiry.

    Note: Python threads cannot be forcibly terminated; callers wrapping
    arbitrary external commands should prefer :class:`SubprocessTestRunner`.
    """
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")

    outcome: list[T] = []
    error: list[BaseException] = []

    def _target() -> None:
        try:
            outcome.append(func())
        except BaseException as exc:
            error.append(exc)

    thread = threading.Thread(target=_target, daemon=True, name="aite-timeout-guard")
    thread.start()
    thread.join(timeout=timeout_seconds)

    if thread.is_alive():
        raise GuardTimeoutError(f"Execution exceeded timeout of {timeout_seconds:.2f}s")
    if error:
        raise error[0]
    return outcome[0]


def evaluate_limits(
    wall_seconds: float,
    cpu_seconds: float,
    peak_memory_mb: float,
    limits: ResourceLimits,
) -> tuple[ResourceViolation, ...]:
    """Compare measured metrics against configured :class:`ResourceLimits`."""
    violations: list[ResourceViolation] = []
    checks = (
        ("wall_seconds", wall_seconds, limits.timeout_seconds),
        ("cpu_seconds", cpu_seconds, limits.max_cpu_seconds),
        ("peak_memory_mb", peak_memory_mb, limits.max_memory_mb),
    )
    for metric, observed, limit in checks:
        if limit is None:
            continue
        if observed > limit:
            violations.append(
                ResourceViolation(
                    metric=metric,
                    observed=observed,
                    limit=limit,
                    severity="error",
                )
            )
        elif observed >= limit * limits.warn_fraction:
            violations.append(
                ResourceViolation(
                    metric=metric,
                    observed=observed,
                    limit=limit,
                    severity="warning",
                )
            )
    return tuple(violations)


class ResourceMonitor:
    """Context manager measuring wall time, CPU time, and peak heap usage."""

    def __init__(
        self,
        limits: ResourceLimits | None = None,
        track_memory: bool = True,
    ) -> None:
        self._limits = limits or ResourceLimits()
        self._track_memory = track_memory
        self._started_tracing = False
        self._wall_start = 0.0
        self._cpu_start = 0.0
        self.snapshot: ResourceSnapshot | None = None

    def __enter__(self) -> ResourceMonitor:
        self._wall_start = time.perf_counter()
        self._cpu_start = time.process_time()
        if self._track_memory:
            if not tracemalloc.is_tracing():
                tracemalloc.start()
                self._started_tracing = True
            else:
                tracemalloc.reset_peak()
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        wall = max(0.0, time.perf_counter() - self._wall_start)
        cpu = max(0.0, time.process_time() - self._cpu_start)
        peak_mb = 0.0
        if self._track_memory and tracemalloc.is_tracing():
            _, peak_bytes = tracemalloc.get_traced_memory()
            peak_mb = peak_bytes / (1024.0 * 1024.0)
            if self._started_tracing:
                tracemalloc.stop()
                self._started_tracing = False

        violations = evaluate_limits(wall, cpu, peak_mb, self._limits)
        self.snapshot = ResourceSnapshot(
            wall_seconds=wall,
            cpu_seconds=cpu,
            peak_memory_mb=peak_mb,
            violations=violations,
        )


class GuardedTestRunner:
    """Decorator runner enforcing timeout and resource budgets on every test."""

    def __init__(
        self,
        inner: TestRunner,
        limits: ResourceLimits | None = None,
        track_memory: bool = True,
    ) -> None:
        self._inner = inner
        self._limits = limits or ResourceLimits()
        self._track_memory = track_memory

    def run_test(self, spec: TestCaseSpec) -> TestResult:
        """Execute ``spec`` through ``inner`` while enforcing limits."""
        effective_timeout = self._limits.timeout_seconds or spec.timeout_seconds
        effective_limits = ResourceLimits(
            timeout_seconds=effective_timeout,
            max_memory_mb=self._limits.max_memory_mb,
            max_cpu_seconds=self._limits.max_cpu_seconds,
            warn_fraction=self._limits.warn_fraction,
        )
        monitor = ResourceMonitor(limits=effective_limits, track_memory=self._track_memory)
        try:
            with monitor:
                result = run_with_timeout(
                    lambda: self._inner.run_test(spec),
                    timeout_seconds=effective_timeout,
                )
        except GuardTimeoutError as exc:
            snap = monitor.snapshot
            return TestResult(
                node_id=spec.node_id,
                status=ExecutionStatus.TIMEOUT,
                duration_ms=(snap.wall_seconds * 1000.0) if snap else effective_timeout * 1000.0,
                error_message=str(exc),
                metadata=snap.to_metadata() if snap else {},
            )

        snap = monitor.snapshot
        merged_meta = dict(result.metadata)
        if snap is not None:
            merged_meta["resources"] = snap.to_metadata()
            if snap.has_errors and result.passed:
                errors = "; ".join(v.message for v in snap.violations if v.severity == "error")
                return TestResult(
                    node_id=result.node_id,
                    status=ExecutionStatus.FAILED,
                    duration_ms=result.duration_ms,
                    stdout=result.stdout,
                    stderr=result.stderr,
                    error_message=f"Resource budget breached: {errors}",
                    exit_code=result.exit_code,
                    attempt=result.attempt,
                    metadata=merged_meta,
                )

        return TestResult(
            node_id=result.node_id,
            status=result.status,
            duration_ms=result.duration_ms,
            stdout=result.stdout,
            stderr=result.stderr,
            error_message=result.error_message,
            exit_code=result.exit_code,
            attempt=result.attempt,
            metadata=merged_meta,
        )
