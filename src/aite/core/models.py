"""Core domain models for test suites, cases, assertions, and run results."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class TestStatus(str, Enum):
    """Lifecycle outcome of an executed test case."""

    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"
    SKIPPED = "skipped"
    XFAIL = "xfail"
    XPASS = "xpass"
    FLAKY = "flaky"

    @property
    def is_success(self) -> bool:
        return self in {TestStatus.PASSED, TestStatus.SKIPPED, TestStatus.XFAIL}

    @property
    def is_failure(self) -> bool:
        return self in {TestStatus.FAILED, TestStatus.ERROR, TestStatus.XPASS}


class TestKind(str, Enum):
    """Category describing the scope of a test case."""

    UNIT = "unit"
    INTEGRATION = "integration"
    CONTRACT = "contract"
    E2E = "e2e"
    PROPERTY = "property"
    REGRESSION = "regression"
    SMOKE = "smoke"


class Severity(str, Enum):
    """Impact severity for failures, gaps, or risk findings."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass(frozen=True, slots=True)
class SourceLocation:
    """Line-and-column span pointing into a repository-relative file."""

    path: str
    start_line: int
    end_line: int | None = None
    start_col: int = 0
    end_col: int | None = None

    def __post_init__(self) -> None:
        if self.start_line < 1:
            raise ValueError(f"start_line must be >= 1, got {self.start_line}")
        if self.end_line is not None and self.end_line < self.start_line:
            raise ValueError("end_line must be >= start_line")

    @property
    def effective_end_line(self) -> int:
        return self.end_line if self.end_line is not None else self.start_line

    @property
    def line_count(self) -> int:
        return self.effective_end_line - self.start_line + 1

    def contains_line(self, line: int) -> bool:
        return self.start_line <= line <= self.effective_end_line

    def format(self) -> str:
        if self.end_line is not None and self.end_line != self.start_line:
            return f"{self.path}:{self.start_line}-{self.end_line}"
        return f"{self.path}:{self.start_line}"


@dataclass(frozen=True, slots=True)
class AssertionRecord:
    """Captured assertion evaluation within a test case."""

    expression: str
    passed: bool
    expected: str | None = None
    actual: str | None = None
    message: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "expression": self.expression,
            "passed": self.passed,
            "expected": self.expected,
            "actual": self.actual,
            "message": self.message,
        }


@dataclass(frozen=True, slots=True)
class TestCase:
    """Static definition of a single test case."""

    id: str
    name: str
    location: SourceLocation | None = None
    kind: TestKind = TestKind.UNIT
    tags: frozenset[str] = field(default_factory=frozenset)
    targets: tuple[str, ...] = ()
    description: str = ""
    timeout_seconds: float | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("TestCase.id must not be empty")
        if not self.name.strip():
            raise ValueError("TestCase.name must not be empty")
        object.__setattr__(self, "tags", frozenset(self.tags))
        object.__setattr__(self, "metadata", dict(self.metadata))

    def matches_tags(
        self,
        *,
        include: Iterable[str] = (),
        exclude: Iterable[str] = (),
    ) -> bool:
        inc = frozenset(include)
        exc = frozenset(exclude)
        if inc and not self.tags.intersection(inc):
            return False
        if exc and self.tags.intersection(exc):
            return False
        return True

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "location": self.location.format() if self.location else None,
            "kind": self.kind.value,
            "tags": sorted(self.tags),
            "targets": list(self.targets),
            "description": self.description,
            "timeout_seconds": self.timeout_seconds,
            "metadata": dict(self.metadata),
        }


@dataclass(frozen=True, slots=True)
class TestSuite:
    """Logical collection of related test cases."""

    name: str
    cases: tuple[TestCase, ...] = ()
    tags: frozenset[str] = field(default_factory=frozenset)
    description: str = ""

    def __post_init__(self) -> None:
        seen: set[str] = set()
        for case in self.cases:
            if case.id in seen:
                raise ValueError(f"Duplicate TestCase id in suite {self.name!r}: {case.id!r}")
            seen.add(case.id)
        object.__setattr__(self, "tags", frozenset(self.tags))

    def __len__(self) -> int:
        return len(self.cases)

    def get_case(self, case_id: str) -> TestCase | None:
        for case in self.cases:
            if case.id == case_id:
                return case
        return None

    def filter_cases(
        self,
        *,
        kinds: Iterable[TestKind] | None = None,
        include_tags: Iterable[str] = (),
        exclude_tags: Iterable[str] = (),
    ) -> TestSuite:
        allowed_kinds = frozenset(kinds) if kinds is not None else None
        filtered = tuple(
            case
            for case in self.cases
            if (allowed_kinds is None or case.kind in allowed_kinds)
            and case.matches_tags(include=include_tags, exclude=exclude_tags)
        )
        return TestSuite(
            name=self.name,
            cases=filtered,
            tags=self.tags,
            description=self.description,
        )


@dataclass(frozen=True, slots=True)
class TestResult:
    """Execution result for a single :class:`TestCase`."""

    case_id: str
    status: TestStatus
    duration_ms: float
    attempts: int = 1
    message: str | None = None
    traceback: str | None = None
    stdout: str = ""
    stderr: str = ""
    assertions: tuple[AssertionRecord, ...] = ()
    timestamp: datetime = field(default_factory=_utc_now)
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.duration_ms < 0:
            raise ValueError(f"duration_ms must be >= 0, got {self.duration_ms}")
        if self.attempts < 1:
            raise ValueError(f"attempts must be >= 1, got {self.attempts}")
        object.__setattr__(self, "metadata", dict(self.metadata))

    @property
    def passed(self) -> bool:
        return self.status.is_success

    @property
    def failed(self) -> bool:
        return self.status.is_failure

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "status": self.status.value,
            "duration_ms": round(self.duration_ms, 3),
            "attempts": self.attempts,
            "message": self.message,
            "traceback": self.traceback,
            "assertions": [a.to_dict() for a in self.assertions],
            "timestamp": self.timestamp.isoformat(),
            "metadata": dict(self.metadata),
        }


@dataclass(frozen=True, slots=True)
class TestRunSummary:
    """Aggregated statistics across a collection of :class:`TestResult` items."""

    suite_name: str
    total: int
    passed: int
    failed: int
    errors: int
    skipped: int
    flaky: int
    duration_ms: float
    failed_case_ids: tuple[str, ...]
    started_at: datetime
    finished_at: datetime

    @property
    def pass_rate(self) -> float:
        executed = self.total - self.skipped
        if executed <= 0:
            return 1.0
        return self.passed / executed

    @property
    def ok(self) -> bool:
        return self.failed == 0 and self.errors == 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "suite_name": self.suite_name,
            "total": self.total,
            "passed": self.passed,
            "failed": self.failed,
            "errors": self.errors,
            "skipped": self.skipped,
            "flaky": self.flaky,
            "duration_ms": round(self.duration_ms, 3),
            "pass_rate": round(self.pass_rate, 4),
            "ok": self.ok,
            "failed_case_ids": list(self.failed_case_ids),
            "started_at": self.started_at.isoformat(),
            "finished_at": self.finished_at.isoformat(),
        }


def summarize_results(
    suite_name: str,
    results: Iterable[TestResult],
    *,
    started_at: datetime | None = None,
    finished_at: datetime | None = None,
) -> TestRunSummary:
    """Compute a :class:`TestRunSummary` from an iterable of test results."""
    items = list(results)
    counts: dict[TestStatus, int] = dict.fromkeys(TestStatus, 0)
    total_ms = 0.0
    failed_ids: list[str] = []

    for res in items:
        counts[res.status] += 1
        total_ms += res.duration_ms
        if res.failed:
            failed_ids.append(res.case_id)

    now = _utc_now()
    start = started_at or (min((r.timestamp for r in items), default=now))
    end = finished_at or (max((r.timestamp for r in items), default=now))

    return TestRunSummary(
        suite_name=suite_name,
        total=len(items),
        passed=counts[TestStatus.PASSED] + counts[TestStatus.XFAIL],
        failed=counts[TestStatus.FAILED] + counts[TestStatus.XPASS],
        errors=counts[TestStatus.ERROR],
        skipped=counts[TestStatus.SKIPPED],
        flaky=counts[TestStatus.FLAKY],
        duration_ms=total_ms,
        failed_case_ids=tuple(failed_ids),
        started_at=start,
        finished_at=end,
    )


__all__ = [
    "AssertionRecord",
    "Severity",
    "SourceLocation",
    "TestCase",
    "TestKind",
    "TestResult",
    "TestRunSummary",
    "TestStatus",
    "TestSuite",
    "summarize_results",
]
