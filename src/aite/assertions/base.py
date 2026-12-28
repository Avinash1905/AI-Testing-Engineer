"""Core assertion rule interfaces, combinators, and evaluation runner."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Mapping, Sequence


class Severity(str, Enum):
    """Severity attached to an assertion failure."""

    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


@dataclass(frozen=True, slots=True)
class AssertionResult:
    """Structured outcome returned when evaluating an ``AssertionRule``."""

    rule_name: str
    passed: bool
    message: str
    severity: Severity = Severity.ERROR
    path: str = "$"
    expected: Any = None
    actual: Any = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule_name": self.rule_name,
            "passed": self.passed,
            "message": self.message,
            "severity": self.severity.value,
            "path": self.path,
            "expected": self.expected,
            "actual": self.actual,
            "metadata": dict(self.metadata),
        }


@dataclass(frozen=True, slots=True)
class AssertionReport:
    """Aggregated outcome across a batch of evaluated assertion rules."""

    results: tuple[AssertionResult, ...]

    @property
    def passed(self) -> bool:
        return all(
            r.passed or r.severity in (Severity.INFO, Severity.WARNING)
            for r in self.results
        )

    @property
    def failures(self) -> tuple[AssertionResult, ...]:
        return tuple(r for r in self.results if not r.passed)

    @property
    def pass_rate(self) -> float:
        if not self.results:
            return 1.0
        return sum(1 for r in self.results if r.passed) / len(self.results)

    def summary(self) -> dict[str, Any]:
        return {
            "total": len(self.results),
            "passed_count": sum(1 for r in self.results if r.passed),
            "failed_count": len(self.failures),
            "pass_rate": round(self.pass_rate, 4),
            "overall_passed": self.passed,
        }


class AssertionRule(ABC):
    """Abstract base class for reusable, composable assertion rules."""

    def __init__(self, name: str, *, severity: Severity = Severity.ERROR) -> None:
        self.name = name
        self.severity = severity

    @abstractmethod
    def evaluate(self, actual: Any, context: Mapping[str, Any] | None = None) -> AssertionResult:
        """Evaluate this rule against ``actual`` and return a structured result."""

    def __and__(self, other: AssertionRule) -> AllOfRule:
        return AllOfRule(f"({self.name} & {other.name})", (self, other))

    def __or__(self, other: AssertionRule) -> AnyOfRule:
        return AnyOfRule(f"({self.name} | {other.name})", (self, other))

    def __invert__(self) -> NotRule:
        return NotRule(f"(~{self.name})", self)


class PredicateRule(AssertionRule):
    """Wraps a Python predicate callable into an ``AssertionRule``."""

    def __init__(
        self,
        name: str,
        predicate: Callable[[Any], bool],
        *,
        message: str = "Predicate assertion failed",
        severity: Severity = Severity.ERROR,
    ) -> None:
        super().__init__(name, severity=severity)
        self._predicate = predicate
        self._message = message

    def evaluate(self, actual: Any, context: Mapping[str, Any] | None = None) -> AssertionResult:
        _ = context
        try:
            ok = bool(self._predicate(actual))
        except Exception as exc:  # noqa: BLE001
            return AssertionResult(
                rule_name=self.name,
                passed=False,
                message=f"{self._message} (raised {type(exc).__name__}: {exc})",
                severity=self.severity,
                actual=actual,
            )
        return AssertionResult(
            rule_name=self.name,
            passed=ok,
            message="ok" if ok else self._message,
            severity=self.severity,
            actual=actual,
        )


class AllOfRule(AssertionRule):
    """Passes only when every child rule passes."""

    def __init__(
        self,
        name: str,
        rules: Sequence[AssertionRule],
        *,
        severity: Severity = Severity.ERROR,
    ) -> None:
        super().__init__(name, severity=severity)
        self.rules = tuple(rules)

    def evaluate(self, actual: Any, context: Mapping[str, Any] | None = None) -> AssertionResult:
        failed = [r.evaluate(actual, context) for r in self.rules]
        errors = [res for res in failed if not res.passed]
        if not errors:
            return AssertionResult(self.name, True, "All child rules passed", self.severity)
        details = "; ".join(f"{e.rule_name}: {e.message}" for e in errors)
        return AssertionResult(
            rule_name=self.name,
            passed=False,
            message=details,
            severity=self.severity,
            actual=actual,
        )


class AnyOfRule(AssertionRule):
    """Passes when at least one child rule passes."""

    def __init__(
        self,
        name: str,
        rules: Sequence[AssertionRule],
        *,
        severity: Severity = Severity.ERROR,
    ) -> None:
        super().__init__(name, severity=severity)
        self.rules = tuple(rules)

    def evaluate(self, actual: Any, context: Mapping[str, Any] | None = None) -> AssertionResult:
        if not self.rules:
            return AssertionResult(self.name, False, "No child rules provided", self.severity)
        outcomes = [r.evaluate(actual, context) for r in self.rules]
        if any(o.passed for o in outcomes):
            return AssertionResult(self.name, True, "At least one child rule passed", self.severity)
        details = "; ".join(f"{o.rule_name}: {o.message}" for o in outcomes)
        return AssertionResult(
            rule_name=self.name,
            passed=False,
            message=f"All branches failed: {details}",
            severity=self.severity,
            actual=actual,
        )


class NotRule(AssertionRule):
    """Inverts the boolean result of a wrapped rule."""

    def __init__(
        self,
        name: str,
        inner: AssertionRule,
        *,
        severity: Severity = Severity.ERROR,
    ) -> None:
        super().__init__(name, severity=severity)
        self.inner = inner

    def evaluate(self, actual: Any, context: Mapping[str, Any] | None = None) -> AssertionResult:
        outcome = self.inner.evaluate(actual, context)
        passed = not outcome.passed
        msg = "Negated rule passed" if passed else f"Expected '{self.inner.name}' to fail"
        return AssertionResult(self.name, passed, msg, self.severity, actual=actual)


class AssertionRunner:
    """Evaluates ordered collections of ``AssertionRule`` instances."""

    def __init__(self, rules: Sequence[AssertionRule] = ()) -> None:
        self._rules: list[AssertionRule] = list(rules)

    def add(self, rule: AssertionRule) -> AssertionRunner:
        self._rules.append(rule)
        return self

    def run(
        self,
        actual: Any,
        *,
        context: Mapping[str, Any] | None = None,
        fail_fast: bool = False,
    ) -> AssertionReport:
        results: list[AssertionResult] = []
        for rule in self._rules:
            res = rule.evaluate(actual, context)
            results.append(res)
            if fail_fast and not res.passed and res.severity in (Severity.ERROR, Severity.CRITICAL):
                break
        return AssertionReport(results=tuple(results))
