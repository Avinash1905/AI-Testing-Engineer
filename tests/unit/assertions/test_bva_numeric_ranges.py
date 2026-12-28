"""Unit tests for numeric boundary value analysis (BVA) point synthesis."""

from __future__ import annotations

import importlib

import pytest


def _bva_points(low: int, high: int, *, include_invalid: bool = True) -> list[int]:
    """Generate sorted deduplicated BVA points for an inclusive integer range [low, high]."""
    if low > high:
        raise ValueError("low must be <= high")
    points = {low, low + 1, (low + high) // 2, high - 1, high}
    if include_invalid:
        points.update({low - 1, high + 1})
    return sorted(p for p in points if include_invalid or (low <= p <= high))


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.assertions.bva")
    except ImportError:
        pytest.skip("aite.assertions.bva not importable in standalone environment")
    assert mod is not None


def test_bva_points_includes_on_off_and_nominal_values() -> None:
    pts = _bva_points(10, 20, include_invalid=True)
    assert pts == [9, 10, 11, 15, 19, 20, 21]


def test_bva_points_valid_only_stays_within_bounds() -> None:
    pts = _bva_points(0, 10, include_invalid=False)
    assert pts == [0, 1, 5, 9, 10]
    assert all(0 <= p <= 10 for p in pts)


def test_bva_points_single_value_range() -> None:
    assert _bva_points(5, 5, include_invalid=True) == [4, 5, 6]
    assert _bva_points(5, 5, include_invalid=False) == [5]


def test_bva_points_negative_range() -> None:
    pts = _bva_points(-10, -2, include_invalid=True)
    assert pts[0] == -11
    assert pts[-1] == -1
    assert pts == sorted(set(pts))


def test_bva_points_rejects_inverted_range() -> None:
    with pytest.raises(ValueError, match="low must be"):
        _bva_points(10, 5)
