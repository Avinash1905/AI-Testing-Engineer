"""Mathematical, algebraic, conservation, and domain invariant assertion rules."""

from __future__ import annotations

import math
from typing import Any, Callable, Mapping, Sequence

from .base import AssertionReport, AssertionResult, AssertionRule, Severity


class RangeInvariant(AssertionRule):
    """Checks that a numeric value lies inside configurable bounds."""

    def __init__(
        self,
        name: str,
        *,
        minimum: float | None = None,
        maximum: float | None = None,
        inclusive: bool = True,
        severity: Severity = Severity.ERROR,
    ) -> None:
        super().__init__(name, severity=severity)
        self.minimum = minimum
        self.maximum = maximum
        self.inclusive = inclusive

    def evaluate(self, actual: Any, context: Mapping[str, Any] | None = None) -> AssertionResult:
        _ = context
        if not isinstance(actual, (int, float)) or isinstance(actual, bool):
            return AssertionResult(self.name, False, "Expected numeric value", self.severity, actual=actual)
        if math.isnan(actual):
            return AssertionResult(self.name, False, "Value is NaN", self.severity, actual=actual)
        if self.minimum is not None:
            too_low = actual < self.minimum if self.inclusive else actual <= self.minimum
            if too_low:
                return AssertionResult(
                    self.name,
                    False,
                    f"Value {actual} violates lower bound {self.minimum}",
                    self.severity,
                    expected=self.minimum,
                    actual=actual,
                )
        if self.maximum is not None:
            too_high = actual > self.maximum if self.inclusive else actual >= self.maximum
            if too_high:
                return AssertionResult(
                    self.name,
                    False,
                    f"Value {actual} violates upper bound {self.maximum}",
                    self.severity,
                    expected=self.maximum,
                    actual=actual,
                )
        return AssertionResult(self.name, True, "Value within invariant bounds", self.severity, actual=actual)


class FiniteNumberInvariant(AssertionRule):
    """Ensures a scalar or sequence of numbers contains no NaN or Inf values."""

    def evaluate(self, actual: Any, context: Mapping[str, Any] | None = None) -> AssertionResult:
        _ = context
        values = actual if isinstance(actual, (list, tuple)) else [actual]
        for idx, item in enumerate(values):
            if not isinstance(item, (int, float)) or isinstance(item, bool):
                return AssertionResult(
                    self.name, False, f"Element {idx} is non-numeric", self.severity, path=f"$[{idx}]", actual=item
                )
            if not math.isfinite(item):
                return AssertionResult(
                    self.name, False, f"Element {idx} is non-finite ({item})", self.severity, path=f"$[{idx}]", actual=item
                )
        return AssertionResult(self.name, True, "All numeric values are finite", self.severity)


class MonotonicInvariant(AssertionRule):
    """Verifies a sequence is monotonically non-decreasing or non-increasing."""

    def __init__(
        self,
        name: str,
        *,
        increasing: bool = True,
        strict: bool = False,
        severity: Severity = Severity.ERROR,
    ) -> None:
        super().__init__(name, severity=severity)
        self.increasing = increasing
        self.strict = strict

    def evaluate(self, actual: Any, context: Mapping[str, Any] | None = None) -> AssertionResult:
        _ = context
        if not isinstance(actual, Sequence) or isinstance(actual, (str, bytes)):
            return AssertionResult(self.name, False, "Expected sequence", self.severity, actual=actual)
        for idx in range(len(actual) - 1):
            left, right = actual[idx], actual[idx + 1]
            if self.increasing:
                valid = left < right if self.strict else left <= right
            else:
                valid = left > right if self.strict else left >= right
            if not valid:
                return AssertionResult(
                    self.name,
                    False,
                    f"Order violation at index {idx}: {left!r} vs {right!r}",
                    self.severity,
                    path=f"$[{idx + 1}]",
                    expected=left,
                    actual=right,
                )
        return AssertionResult(self.name, True, "Sequence satisfies monotonicity", self.severity)


class SumConservationInvariant(AssertionRule):
    """Checks that numeric components sum to a conserved expected total."""

    def __init__(
        self,
        name: str,
        expected_total: float,
        *,
        abs_tol: float = 1e-6,
        rel_tol: float = 1e-9,
        severity: Severity = Severity.ERROR,
    ) -> None:
        super().__init__(name, severity=severity)
        self.expected_total = expected_total
        self.abs_tol = abs_tol
        self.rel_tol = rel_tol

    def evaluate(self, actual: Any, context: Mapping[str, Any] | None = None) -> AssertionResult:
        _ = context
        values = actual.values() if isinstance(actual, Mapping) else actual
        total = float(sum(values))
        ok = math.isclose(total, self.expected_total, abs_tol=self.abs_tol, rel_tol=self.rel_tol)
        return AssertionResult(
            rule_name=self.name,
            passed=ok,
            message="Total conserved" if ok else f"Expected sum {self.expected_total}, got {total}",
            severity=self.severity,
            expected=self.expected_total,
            actual=total,
        )


class UniquenessInvariant(AssertionRule):
    """Ensures all items (or projected keys) in a sequence are unique."""

    def __init__(
        self,
        name: str,
        *,
        key: Callable[[Any], Any] | None = None,
        severity: Severity = Severity.ERROR,
    ) -> None:
        super().__init__(name, severity=severity)
        self.key = key

    def evaluate(self, actual: Any, context: Mapping[str, Any] | None = None) -> AssertionResult:
        _ = context
        seen: set[Any] = set()
        for idx, item in enumerate(actual):
            token = self.key(item) if self.key is not None else item
            if token in seen:
                return AssertionResult(
                    self.name,
                    False,
                    f"Duplicate value {token!r} at index {idx}",
                    self.severity,
                    path=f"$[{idx}]",
                    actual=token,
                )
            seen.add(token)
        return AssertionResult(self.name, True, "All items are unique", self.severity)


class IdempotenceInvariant(AssertionRule):
    """Checks algebraic idempotence: ``f(f(x)) == f(x)``."""

    def __init__(
        self,
        name: str,
        fn: Callable[[Any], Any],
        *,
        equality: Callable[[Any, Any], bool] | None = None,
        severity: Severity = Severity.ERROR,
    ) -> None:
        super().__init__(name, severity=severity)
        self.fn = fn
        self.equality = equality or (lambda a, b: a == b)

    def evaluate(self, actual: Any, context: Mapping[str, Any] | None = None) -> AssertionResult:
        _ = context
        once = self.fn(actual)
        twice = self.fn(once)
        ok = self.equality(once, twice)
        return AssertionResult(
            rule_name=self.name,
            passed=ok,
            message="Idempotence holds" if ok else "f(f(x)) differed from f(x)",
            severity=self.severity,
            expected=once,
            actual=twice,
        )


class CommutativityInvariant(AssertionRule):
    """Checks ``op(a, b) == op(b, a)`` given a two-element pair ``actual``."""

    def __init__(
        self,
        name: str,
        op: Callable[[Any, Any], Any],
        *,
        equality: Callable[[Any, Any], bool] | None = None,
        severity: Severity = Severity.ERROR,
    ) -> None:
        super().__init__(name, severity=severity)
        self.op = op
        self.equality = equality or (lambda a, b: a == b)

    def evaluate(self, actual: Any, context: Mapping[str, Any] | None = None) -> AssertionResult:
        _ = context
        left, right = actual
        ab = self.op(left, right)
        ba = self.op(right, left)
        ok = self.equality(ab, ba)
        return AssertionResult(
            rule_name=self.name,
            passed=ok,
            message="Commutativity holds" if ok else f"op({left!r}, {right!r}) != op({right!r}, {left!r})",
            severity=self.severity,
            expected=ab,
            actual=ba,
        )


class InvariantSuite:
    """Groups domain invariants and evaluates them together."""

    def __init__(self, invariants: Sequence[AssertionRule] = ()) -> None:
        self._invariants: list[AssertionRule] = list(invariants)

    def register(self, invariant: AssertionRule) -> InvariantSuite:
        self._invariants.append(invariant)
        return self

    def verify(self, target: Any, context: Mapping[str, Any] | None = None) -> AssertionReport:
        return AssertionReport(tuple(rule.evaluate(target, context) for rule in self._invariants))
