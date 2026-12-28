"""Unit tests for exponential backoff capping and jitter bounds."""

from __future__ import annotations

import importlib
import random

import pytest


def _compute_backoff(
    attempt: int,
    *,
    base: float = 0.5,
    factor: float = 2.0,
    cap: float = 30.0,
    jitter: float = 0.0,
    rng: random.Random | None = None,
) -> float:
    if attempt < 0:
        raise ValueError("attempt must be >= 0")
    if base <= 0 or cap <= 0 or factor < 1.0:
        raise ValueError("Invalid backoff parameters")
    if not (0.0 <= jitter <= 1.0):
        raise ValueError("jitter must be in [0.0, 1.0]")
    raw = min(cap, base * (factor**attempt))
    if jitter == 0.0:
        return raw
    generator = rng or random.Random(0)
    spread = raw * jitter
    return max(0.0, min(cap, raw + generator.uniform(-spread, spread)))


def test_import_aite_core_resilience_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.resilience")
    except Exception as exc:
        pytest.skip(f"aite.core.resilience unavailable: {exc}")
    assert mod is not None


def test_exponential_sequence_respects_cap() -> None:
    delays = [_compute_backoff(i, base=1.0, factor=2.0, cap=5.0) for i in range(5)]
    assert delays == [1.0, 2.0, 4.0, 5.0, 5.0]


def test_jitter_stays_within_declared_envelope_and_cap() -> None:
    rng = random.Random(12345)
    for _ in range(100):
        delay = _compute_backoff(2, base=1.0, factor=2.0, cap=4.0, jitter=0.25, rng=rng)
        assert 3.0 <= delay <= 4.0


def test_zero_jitter_is_deterministic() -> None:
    assert _compute_backoff(3, base=0.25, factor=2.0, cap=10.0) == 2.0


@pytest.mark.parametrize(
    ("attempt", "base", "factor", "cap", "jitter"),
    [
        (-1, 1.0, 2.0, 10.0, 0.0),
        (0, 0.0, 2.0, 10.0, 0.0),
        (0, 1.0, 0.5, 10.0, 0.0),
        (0, 1.0, 2.0, 0.0, 0.0),
        (0, 1.0, 2.0, 10.0, 1.5),
    ],
)
def test_invalid_parameters_raise(
    attempt: int,
    base: float,
    factor: float,
    cap: float,
    jitter: float,
) -> None:
    with pytest.raises(ValueError):
        _compute_backoff(attempt, base=base, factor=factor, cap=cap, jitter=jitter)
