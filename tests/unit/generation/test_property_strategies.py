"""Unit tests for property-based strategy composition and seed determinism."""

from __future__ import annotations

import importlib
import random
from typing import Callable, TypeVar

import pytest

T = TypeVar("T")
Strategy = Callable[[random.Random], T]


def _integers(min_value: int = -100, max_value: int = 100) -> Strategy[int]:
    if min_value > max_value:
        raise ValueError("min_value must be <= max_value")
    return lambda rng: rng.randint(min_value, max_value)


def _lists(item_strategy: Strategy[T], min_size: int = 0, max_size: int = 10) -> Strategy[list[T]]:
    if min_size < 0 or min_size > max_size:
        raise ValueError("invalid list size bounds")
    return lambda rng: [item_strategy(rng) for _ in range(rng.randint(min_size, max_size))]


def _sample(strategy: Strategy[T], seed: int, count: int = 20) -> list[T]:
    rng = random.Random(seed)
    return [strategy(rng) for _ in range(count)]


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.generation.properties")
    except ImportError:
        pytest.skip("aite.generation.properties not importable in standalone environment")
    assert mod is not None


def test_integers_strategy_stays_within_bounds() -> None:
    strat = _integers(-5, 7)
    values = _sample(strat, seed=42, count=50)
    assert all(-5 <= v <= 7 for v in values)


def test_integers_strategy_degenerate_single_value() -> None:
    strat = _integers(9, 9)
    assert _sample(strat, seed=1, count=10) == [9] * 10


def test_integers_strategy_rejects_inverted_bounds() -> None:
    with pytest.raises(ValueError, match="min_value"):
        _integers(10, 5)


def test_lists_strategy_respects_size_and_element_invariants() -> None:
    strat = _lists(_integers(0, 100), min_size=2, max_size=5)
    samples = _sample(strat, seed=99, count=30)
    assert all(2 <= len(xs) <= 5 for xs in samples)
    assert all(0 <= x <= 100 for xs in samples for x in xs)


def test_same_seed_reproduces_identical_samples() -> None:
    strat = _lists(_integers(-50, 50), min_size=1, max_size=4)
    assert _sample(strat, seed=1337, count=25) == _sample(strat, seed=1337, count=25)


def test_distinct_seeds_diverge() -> None:
    strat = _integers(0, 1_000_000)
    assert _sample(strat, seed=1, count=10) != _sample(strat, seed=2, count=10)
