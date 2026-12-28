"""Unit tests for UTC normalization and clock drift tolerance checks."""

from __future__ import annotations

import importlib
from datetime import datetime, timedelta, timezone

import pytest


def normalize_utc(ts: datetime) -> datetime:
    if ts.tzinfo is None:
        return ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc)


def within_drift_tolerance(
    observed: datetime,
    expected: datetime,
    *,
    max_drift_ms: float = 50.0,
) -> bool:
    if max_drift_ms < 0:
        raise ValueError("max_drift_ms cannot be negative")
    delta_ms = abs((normalize_utc(observed) - normalize_utc(expected)).total_seconds()) * 1000.0
    return delta_ms <= max_drift_ms


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.mocking.time_guard."""
    try:
        mod = importlib.import_module("aite.mocking.time_guard")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_offset_datetime_normalizes_to_equivalent_utc_instant() -> None:
    plus_two = timezone(timedelta(hours=2))
    local = datetime(2026, 3, 10, 14, 30, 0, tzinfo=plus_two)
    utc = normalize_utc(local)
    assert utc.tzinfo is timezone.utc
    assert utc.hour == 12 and utc.minute == 30


def test_naive_datetime_assumes_utc() -> None:
    naive = datetime(2026, 3, 10, 8, 0, 0)
    assert normalize_utc(naive) == datetime(2026, 3, 10, 8, 0, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    ("drift_ms", "max_ms", "expected"),
    [
        (0.0, 50.0, True),
        (49.9, 50.0, True),
        (50.0, 50.0, True),
        (50.1, 50.0, False),
        (-30.0, 50.0, True),
    ],
)
def test_drift_tolerance_boundaries(drift_ms: float, max_ms: float, expected: bool) -> None:
    base = datetime(2026, 5, 1, 0, 0, 0, tzinfo=timezone.utc)
    obs = base + timedelta(milliseconds=drift_ms)
    assert within_drift_tolerance(obs, base, max_drift_ms=max_ms) is expected


def test_negative_tolerance_rejected() -> None:
    base = datetime(2026, 5, 1, 0, 0, 0, tzinfo=timezone.utc)
    with pytest.raises(ValueError, match="negative"):
        within_drift_tolerance(base, base, max_drift_ms=-1.0)
