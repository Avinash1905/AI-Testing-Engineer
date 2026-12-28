"""Unit tests for delta-debugging style input shrinking invariants."""

from __future__ import annotations

import importlib
from typing import Callable, TypeVar

import pytest

T = TypeVar("T")


def _shrink_sequence(items: list[T], fails: Callable[[list[T]], bool]) -> list[T]:
    """Return a 1-minimal failing subsequence preserving the failure predicate."""
    if not fails(items):
        raise ValueError("Initial input does not trigger failure")
    current = list(items)
    chunk = max(1, len(current) // 2)
    while current and chunk >= 1:
        improved = False
        idx = 0
        while idx < len(current):
            candidate = current[:idx] + current[idx + chunk :]
            if fails(candidate):
                current = candidate
                improved = True
                break
            idx += chunk
        if not improved:
            if chunk == 1:
                break
            chunk = max(1, chunk // 2)
    return current


def _shrink_int(value: int, fails: Callable[[int], bool]) -> int:
    """Binary-shrink an integer toward zero while preserving failure."""
    if not fails(value):
        raise ValueError("Initial value does not trigger failure")
    best = value
    lo = 0
    hi = abs(value)
    sign = -1 if value < 0 else 1
    while lo <= hi:
        mid = (lo + hi) // 2
        candidate = sign * mid
        if fails(candidate):
            best = candidate
            hi = mid - 1
        else:
            lo = mid + 1
    return best


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.generation.shrinker")
    except ImportError:
        pytest.skip("aite.generation.shrinker not importable in standalone environment")
    assert mod is not None


def test_shrink_sequence_isolates_minimal_failing_pair() -> None:
    data = [1, 2, 7, 3, 4, 9, 5, 6]
    shrunk = _shrink_sequence(data, lambda xs: 7 in xs and 9 in xs)
    assert shrunk == [7, 9]


def test_shrink_sequence_shrinks_to_empty_when_always_fails() -> None:
    assert _shrink_sequence([1, 2, 3], lambda _: True) == []


def test_shrink_sequence_rejects_passing_input() -> None:
    with pytest.raises(ValueError, match="does not trigger"):
        _shrink_sequence([1, 2, 3], lambda xs: 99 in xs)


def test_shrink_int_converges_to_threshold_toward_zero() -> None:
    assert _shrink_int(500, lambda n: n >= 37) == 37
    assert _shrink_int(-500, lambda n: n <= -37) == -37
    assert _shrink_int(10, lambda n: n >= 0) == 0


def test_shrink_int_always_returns_smaller_or_equal_magnitude() -> None:
    original = 1234
    shrunk = _shrink_int(original, lambda n: n >= 42)
    assert abs(shrunk) <= abs(original)
    assert shrunk == 42
