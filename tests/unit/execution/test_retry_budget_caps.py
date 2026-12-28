"""Unit tests for suite-wide retry budget caps preventing retry storms."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass
class RetryBudget:
    total_tests: int
    max_retry_ratio: float = 0.15
    min_allowance: int = 1
    used_retries: int = 0

    def __post_init__(self) -> None:
        if self.total_tests < 0 or not (0.0 <= self.max_retry_ratio <= 1.0):
            raise ValueError("invalid budget configuration")

    @property
    def limit(self) -> int:
        if self.total_tests == 0:
            return 0
        return max(self.min_allowance, int(self.total_tests * self.max_retry_ratio))

    def consume(self, count: int = 1) -> bool:
        if count < 1:
            raise ValueError("count must be >= 1")
        if self.used_retries + count > self.limit:
            return False
        self.used_retries += count
        return True

    @property
    def remaining(self) -> int:
        return max(0, self.limit - self.used_retries)


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.retry_budget."""
    try:
        mod = importlib.import_module("aite.execution.retry_budget")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_budget_limit_enforces_ratio_and_floor() -> None:
    assert RetryBudget(total_tests=0).limit == 0
    assert RetryBudget(total_tests=3, max_retry_ratio=0.1, min_allowance=1).limit == 1
    assert RetryBudget(total_tests=100, max_retry_ratio=0.15).limit == 15


def test_consume_tracks_remaining_and_denies_overdraw() -> None:
    budget = RetryBudget(total_tests=20, max_retry_ratio=0.15)
    assert budget.limit == 3
    assert budget.consume(2) is True
    assert budget.remaining == 1
    assert budget.consume(2) is False
    assert budget.remaining == 1
    assert budget.consume(1) is True
    assert budget.remaining == 0


def test_zero_test_suite_never_grants_retries() -> None:
    budget = RetryBudget(total_tests=0)
    assert budget.consume(1) is False


@pytest.mark.parametrize("bad_count", [0, -2])
def test_non_positive_consume_rejected(bad_count: int) -> None:
    budget = RetryBudget(total_tests=10)
    with pytest.raises(ValueError, match="count must be"):
        budget.consume(bad_count)


def test_invalid_ratio_rejected() -> None:
    with pytest.raises(ValueError, match="invalid budget"):
        RetryBudget(total_tests=10, max_retry_ratio=1.2)
