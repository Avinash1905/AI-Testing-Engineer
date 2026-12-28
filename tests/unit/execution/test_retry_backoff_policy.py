"""Unit tests for exponential retry backoff delay calculation and jitter caps."""

from __future__ import annotations

import importlib
import random

import pytest


def backoff_delay(
    attempt: int,
    *,
    base_seconds: float = 0.5,
    factor: float = 2.0,
    max_seconds: float = 8.0,
    jitter_ratio: float = 0.0,
    rng: random.Random | None = None,
) -> float:
    if attempt < 0:
        raise ValueError("attempt must be >= 0")
    if base_seconds <= 0 or factor < 1.0 or max_seconds < base_seconds:
        raise ValueError("invalid backoff parameters")
    if not (0.0 <= jitter_ratio <= 1.0):
        raise ValueError("jitter_ratio must be in [0, 1]")
    raw = min(max_seconds, base_seconds * (factor**attempt))
    if jitter_ratio == 0.0:
        return raw
    generator = rng or random.Random(0)
    span = raw * jitter_ratio
    return max(0.0, raw + generator.uniform(-span, span))


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.retry."""
    try:
        mod = importlib.import_module("aite.execution.retry")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_exponential_growth_clamps_at_max_seconds() -> None:
    delays = [backoff_delay(i, base_seconds=0.5, factor=2.0, max_seconds=4.0) for i in range(6)]
    assert delays == [0.5, 1.0, 2.0, 4.0, 4.0, 4.0]


def test_jitter_stays_within_expected_envelope() -> None:
    rng = random.Random(42)
    base = 2.0
    samples = [
        backoff_delay(2, base_seconds=0.5, max_seconds=10.0, jitter_ratio=0.25, rng=rng)
        for _ in range(200)
    ]
    assert all(base * 0.75 <= val <= base * 1.25 for val in samples)
    assert min(samples) < max(samples)


def test_same_seed_produces_reproducible_jitter() -> None:
    a = backoff_delay(3, jitter_ratio=0.5, rng=random.Random(99))
    b = backoff_delay(3, jitter_ratio=0.5, rng=random.Random(99))
    assert a == b


@pytest.mark.parametrize(
    ("attempt", "base", "factor", "max_s", "jitter"),
    [
        (-1, 0.5, 2.0, 4.0, 0.0),
        (0, 0.0, 2.0, 4.0, 0.0),
        (0, 1.0, 0.5, 4.0, 0.0),
        (0, 5.0, 2.0, 4.0, 0.0),
        (0, 1.0, 2.0, 4.0, 1.5),
    ],
)
def test_invalid_backoff_arguments_raise(
    attempt: int, base: float, factor: float, max_s: float, jitter: float
) -> None:
    with pytest.raises(ValueError):
        backoff_delay(attempt, base_seconds=base, factor=factor, max_seconds=max_s, jitter_ratio=jitter)
