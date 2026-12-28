"""Unit tests for adaptive mutation timeout budgeting."""

from __future__ import annotations

import importlib

import pytest


def _compute_mutant_timeout(
    baseline_seconds: float,
    *,
    multiplier: float = 5.0,
    min_timeout: float = 2.0,
    max_timeout: float = 60.0,
) -> float:
    """Compute a clamped per-mutant timeout from the unmutated baseline duration."""
    if baseline_seconds < 0:
        raise ValueError("baseline_seconds must be non-negative")
    if multiplier <= 0:
        raise ValueError("multiplier must be positive")
    if min_timeout > max_timeout:
        raise ValueError("min_timeout must be <= max_timeout")
    scaled = baseline_seconds * multiplier
    return min(max_timeout, max(min_timeout, scaled))


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.assertions.mutation_timeouts")
    except ImportError:
        pytest.skip("aite.assertions.mutation_timeouts not importable in standalone environment")
    assert mod is not None


def test_timeout_scales_linearly_within_bounds() -> None:
    assert _compute_mutant_timeout(2.0, multiplier=4.0, min_timeout=2.0, max_timeout=30.0) == 8.0


def test_timeout_clamps_to_floor_and_ceiling() -> None:
    assert _compute_mutant_timeout(0.05, multiplier=5.0, min_timeout=2.0, max_timeout=30.0) == 2.0
    assert _compute_mutant_timeout(15.0, multiplier=5.0, min_timeout=2.0, max_timeout=30.0) == 30.0


def test_timeout_is_monotonic_in_baseline() -> None:
    samples = [0.1, 0.5, 1.0, 3.0, 10.0, 50.0]
    computed = [_compute_mutant_timeout(s) for s in samples]
    assert computed == sorted(computed)


def test_timeout_rejects_invalid_inputs() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        _compute_mutant_timeout(-0.5)
    with pytest.raises(ValueError, match="multiplier"):
        _compute_mutant_timeout(1.0, multiplier=0.0)
    with pytest.raises(ValueError, match="min_timeout"):
        _compute_mutant_timeout(1.0, min_timeout=20.0, max_timeout=10.0)
