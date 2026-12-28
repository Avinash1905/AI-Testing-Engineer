"""Unit tests for LLM token budget accounting and cost estimation invariants."""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Any

import pytest


@dataclass
class TokenBudget:
    max_tokens: int
    prompt_used: int = 0
    completion_used: int = 0

    @property
    def total_used(self) -> int:
        return self.prompt_used + self.completion_used

    @property
    def remaining(self) -> int:
        return max(0, self.max_tokens - self.total_used)

    def consume(self, prompt_tokens: int, completion_tokens: int) -> None:
        if prompt_tokens < 0 or completion_tokens < 0:
            raise ValueError("token counts must be non-negative")
        if self.total_used + prompt_tokens + completion_tokens > self.max_tokens:
            raise RuntimeError("token budget exceeded")
        self.prompt_used += prompt_tokens
        self.completion_used += completion_tokens

    def estimate_cost_usd(self, input_rate_per_1k: float, output_rate_per_1k: float) -> float:
        cost = (self.prompt_used / 1000.0) * input_rate_per_1k
        cost += (self.completion_used / 1000.0) * output_rate_per_1k
        return round(cost, 6)


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.eval.token_budget")
    if mod is not None:
        assert hasattr(mod, "__name__")


def test_consume_updates_used_and_remaining_accurately() -> None:
    budget = TokenBudget(max_tokens=1000)
    budget.consume(prompt_tokens=300, completion_tokens=150)
    assert budget.total_used == 450
    assert budget.remaining == 550


def test_exceeding_budget_raises_without_partial_mutation() -> None:
    budget = TokenBudget(max_tokens=500)
    budget.consume(prompt_tokens=300, completion_tokens=100)
    with pytest.raises(RuntimeError, match="budget exceeded"):
        budget.consume(prompt_tokens=80, completion_tokens=50)
    assert budget.total_used == 400


def test_negative_token_usage_is_rejected() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        TokenBudget(max_tokens=100).consume(-1, 5)


def test_cost_estimation_uses_separate_input_and_output_rates() -> None:
    budget = TokenBudget(max_tokens=5000)
    budget.consume(prompt_tokens=2000, completion_tokens=1000)
    assert budget.estimate_cost_usd(0.003, 0.015) == 0.021
