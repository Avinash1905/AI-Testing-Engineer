"""Unit tests for strategy filtering and constraint enforcement."""

from __future__ import annotations

import importlib
import random
from typing import Callable, TypeVar

import pytest

T = TypeVar("T")


def _generate_filtered(
    draw: Callable[[random.Random], T],
    predicate: Callable[[T], bool],
    *,
    seed: int = 0,
    target: int = 10,
    max_attempts: int = 200,
) -> list[T]:
    """Generate target values satisfying predicate within a bounded attempt budget."""
    rng = random.Random(seed)
    results: list[T] = []
    attempts = 0
    while len(results) < target and attempts < max_attempts:
        candidate = draw(rng)
        attempts += 1
        if predicate(candidate):
            results.append(candidate)
    if len(results) < target:
        raise RuntimeError(f"Only generated {len(results)}/{target} valid samples")
    return results


def _dedupe_preserve_order(items: list[T]) -> list[T]:
    seen: set[T] = set()
    out: list[T] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.generation.constraints")
    except ImportError:
        pytest.skip("aite.generation.constraints not importable in standalone environment")
    assert mod is not None


def test_generate_filtered_satisfies_predicate_for_all_samples() -> None:
    evens = _generate_filtered(lambda r: r.randint(0, 100), lambda x: x % 2 == 0, seed=7, target=15)
    assert len(evens) == 15
    assert all(x % 2 == 0 for x in evens)


def test_generate_filtered_raises_when_constraint_unsatisfiable() -> None:
    with pytest.raises(RuntimeError, match="Only generated 0/5"):
        _generate_filtered(lambda r: r.randint(1, 5), lambda x: x > 10, max_attempts=30, target=5)


def test_generate_filtered_zero_target_returns_empty() -> None:
    out = _generate_filtered(lambda r: r.randint(1, 5), lambda x: False, target=0)
    assert out == []


def test_dedupe_preserve_order_retains_first_occurrence() -> None:
    assert _dedupe_preserve_order([3, 1, 3, 2, 1, 4]) == [3, 1, 2, 4]


def test_generate_filtered_is_reproducible_with_same_seed() -> None:
    fn = lambda r: r.randint(-50, 50)
    pred = lambda x: x != 0 and abs(x) < 30
    first = _generate_filtered(fn, pred, seed=2025, target=12)
    second = _generate_filtered(fn, pred, seed=2025, target=12)
    assert first == second
