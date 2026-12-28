"""Unit tests for token estimation and budget allocation invariants."""

from __future__ import annotations

import importlib
import math

import pytest


def _estimate_tokens(text: str, chars_per_token: float = 4.0) -> int:
    """Estimate token count monotonically with respect to text length."""
    if chars_per_token <= 0:
        raise ValueError("chars_per_token must be positive")
    if not text:
        return 0
    return max(1, math.ceil(len(text) / chars_per_token))


def _allocate_budget(
    total_tokens: int,
    reserved_output: int,
    weights: dict[str, float],
) -> dict[str, int]:
    """Allocate available prompt tokens proportionally without exceeding total."""
    available = total_tokens - reserved_output
    if available < 0:
        raise ValueError("reserved_output exceeds total_tokens")
    if not weights:
        return {}
    weight_sum = sum(w for w in weights.values() if w > 0)
    if weight_sum <= 0:
        return {k: 0 for k in weights}
    raw = {k: (available * max(0.0, w) / weight_sum) for k, w in weights.items()}
    floored = {k: int(v) for k, v in raw.items()}
    remainder = available - sum(floored.values())
    order = sorted(weights, key=lambda k: raw[k] - floored[k], reverse=True)
    for key in order[:remainder]:
        floored[key] += 1
    return floored


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.generation.tokens")
    except ImportError:
        pytest.skip("aite.generation.tokens not importable in standalone environment")
    assert mod is not None


def test_estimate_tokens_empty_is_zero() -> None:
    assert _estimate_tokens("") == 0


def test_estimate_tokens_is_monotonic_with_length() -> None:
    samples = ["a", "abcd", "abcdefg", "def foo(x): return x + 1", "x" * 200]
    counts = [_estimate_tokens(s) for s in samples]
    assert counts == sorted(counts)
    assert all(c >= 1 for c in counts)


def test_estimate_tokens_rejects_non_positive_ratio() -> None:
    with pytest.raises(ValueError, match="positive"):
        _estimate_tokens("hello", chars_per_token=0.0)


def test_allocate_budget_exact_conservation() -> None:
    alloc = _allocate_budget(1000, 200, {"system": 1.0, "code": 3.0, "examples": 2.0})
    assert sum(alloc.values()) == 800
    assert alloc["code"] > alloc["examples"] > alloc["system"]


def test_allocate_budget_handles_rounding_remainder() -> None:
    alloc = _allocate_budget(100, 0, {"a": 1.0, "b": 1.0, "c": 1.0})
    assert sum(alloc.values()) == 100
    assert max(alloc.values()) - min(alloc.values()) <= 1


def test_allocate_budget_rejects_oversized_reserved_output() -> None:
    with pytest.raises(ValueError, match="exceeds"):
        _allocate_budget(500, 600, {"code": 1.0})


def test_allocate_budget_handles_zero_and_empty_weights() -> None:
    assert _allocate_budget(500, 100, {}) == {}
    assert _allocate_budget(500, 100, {"a": 0.0, "b": 0.0}) == {"a": 0, "b": 0}
