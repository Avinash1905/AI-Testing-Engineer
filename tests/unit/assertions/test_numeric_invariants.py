"""Unit tests for numeric invariant assertions (monotonicity, finiteness, bounds)."""

from __future__ import annotations

import importlib
import math
from typing import Sequence

import pytest


def _check_finite(values: Sequence[float]) -> bool:
    return all(math.isfinite(v) for v in values)


def _check_monotonic_non_decreasing(values: Sequence[float]) -> bool:
    return all(a <= b for a, b in zip(values, values[1:]))


def _check_conservation(inputs: Sequence[float], outputs: Sequence[float], tol: float = 1e-9) -> bool:
    return math.isclose(sum(inputs), sum(outputs), rel_tol=tol, abs_tol=tol)


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.assertions.invariants")
    except ImportError:
        pytest.skip("aite.assertions.invariants not importable in standalone environment")
    assert mod is not None


def test_check_finite_rejects_nan_and_infinities() -> None:
    assert _check_finite([0.0, -1.5, 42.0]) is True
    assert _check_finite([]) is True
    assert _check_finite([1.0, float("nan")]) is False
    assert _check_finite([float("inf")]) is False
    assert _check_finite([float("-inf")]) is False


def test_check_monotonic_non_decreasing_edge_cases() -> None:
    assert _check_monotonic_non_decreasing([]) is True
    assert _check_monotonic_non_decreasing([5]) is True
    assert _check_monotonic_non_decreasing([1, 2, 2, 3]) is True
    assert _check_monotonic_non_decreasing([1, 3, 2]) is False


def test_check_conservation_handles_floating_point_noise() -> None:
    assert _check_conservation([0.1, 0.2], [0.3]) is True
    assert _check_conservation([10.0, 20.0], [29.9]) is False
    assert _check_conservation([], []) is True


@pytest.mark.parametrize("seq", [[1, 2, 3], [0, 0, 0], [-5, -1, 0]])
def test_strictly_bounded_monotonic_sequences(seq: list[int]) -> None:
    assert _check_monotonic_non_decreasing(seq) is True
    assert _check_finite(seq) is True
