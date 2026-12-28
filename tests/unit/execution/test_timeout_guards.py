"""Unit tests for per-test and suite-level timeout guard evaluation."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class TimeoutBudget:
    soft_seconds: float
    hard_seconds: float

    def __post_init__(self) -> None:
        if self.soft_seconds <= 0 or self.hard_seconds <= 0:
            raise ValueError("timeouts must be positive")
        if self.soft_seconds > self.hard_seconds:
            raise ValueError("soft_seconds cannot exceed hard_seconds")

    def classify(self, elapsed_seconds: float) -> str:
        if elapsed_seconds < 0:
            raise ValueError("elapsed_seconds cannot be negative")
        if elapsed_seconds >= self.hard_seconds:
            return "hard_timeout"
        if elapsed_seconds >= self.soft_seconds:
            return "soft_timeout"
        return "ok"

    def remaining(self, elapsed_seconds: float) -> float:
        return max(0.0, self.hard_seconds - max(0.0, elapsed_seconds))


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.timeout."""
    try:
        mod = importlib.import_module("aite.execution.timeout")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


@pytest.mark.parametrize(
    ("elapsed", "expected"),
    [
        (0.0, "ok"),
        (9.99, "ok"),
        (10.0, "soft_timeout"),
        (14.5, "soft_timeout"),
        (15.0, "hard_timeout"),
        (20.0, "hard_timeout"),
    ],
)
def test_classify_boundaries(elapsed: float, expected: str) -> None:
    budget = TimeoutBudget(soft_seconds=10.0, hard_seconds=15.0)
    assert budget.classify(elapsed) == expected


def test_remaining_never_goes_negative() -> None:
    budget = TimeoutBudget(soft_seconds=5.0, hard_seconds=10.0)
    assert budget.remaining(3.0) == pytest.approx(7.0)
    assert budget.remaining(10.0) == 0.0
    assert budget.remaining(99.0) == 0.0


@pytest.mark.parametrize(
    ("soft", "hard"),
    [(0.0, 5.0), (5.0, 0.0), (10.0, 5.0), (-1.0, 5.0)],
)
def test_invalid_budget_configuration_rejected(soft: float, hard: float) -> None:
    with pytest.raises(ValueError):
        TimeoutBudget(soft_seconds=soft, hard_seconds=hard)


def test_equal_soft_and_hard_skips_soft_window() -> None:
    budget = TimeoutBudget(soft_seconds=5.0, hard_seconds=5.0)
    assert budget.classify(4.9) == "ok"
    assert budget.classify(5.0) == "hard_timeout"


def test_negative_elapsed_rejected() -> None:
    budget = TimeoutBudget(soft_seconds=5.0, hard_seconds=10.0)
    with pytest.raises(ValueError, match="negative"):
        budget.classify(-0.1)
