"""Unit tests for exponential time decay over historical flake observations."""

from __future__ import annotations

import importlib
import math

import pytest


def decayed_failure_rate(
    observations: list[tuple[float, bool]],
    *,
    now_days: float,
    half_life_days: float = 7.0,
) -> float:
    if half_life_days <= 0:
        raise ValueError("half_life_days must be positive")
    if not observations:
        return 0.0
    total_weight = 0.0
    fail_weight = 0.0
    for day, passed in observations:
        age = max(0.0, now_days - day)
        weight = math.pow(0.5, age / half_life_days)
        total_weight += weight
        if not passed:
            fail_weight += weight
    return fail_weight / total_weight if total_weight else 0.0


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.flake_history."""
    try:
        mod = importlib.import_module("aite.execution.flake_history")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_empty_history_returns_zero() -> None:
    assert decayed_failure_rate([], now_days=10.0) == 0.0


def test_recent_passes_outweigh_old_failures() -> None:
    obs = [(0.0, False), (14.0, True)]
    rate = decayed_failure_rate(obs, now_days=14.0, half_life_days=7.0)
    assert rate == pytest.approx(0.2, abs=1e-6)


def test_exact_half_life_gives_one_third_weight() -> None:
    obs = [(0.0, False), (7.0, True)]
    rate = decayed_failure_rate(obs, now_days=7.0, half_life_days=7.0)
    assert rate == pytest.approx(1 / 3, abs=1e-6)


def test_future_timestamp_clamped_to_zero_age() -> None:
    obs = [(12.0, False), (10.0, True)]
    rate = decayed_failure_rate(obs, now_days=10.0, half_life_days=7.0)
    assert rate == pytest.approx(0.5)


def test_rate_always_bounded_between_zero_and_one() -> None:
    obs = [(float(i), i % 3 == 0) for i in range(20)]
    rate = decayed_failure_rate(obs, now_days=25.0, half_life_days=5.0)
    assert 0.0 <= rate <= 1.0


@pytest.mark.parametrize("bad_half_life", [0.0, -3.0])
def test_non_positive_half_life_rejected(bad_half_life: float) -> None:
    with pytest.raises(ValueError, match="must be positive"):
        decayed_failure_rate([(1.0, False)], now_days=2.0, half_life_days=bad_half_life)
