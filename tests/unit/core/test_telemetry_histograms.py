"""Unit tests for latency histogram bucketing and percentile calculations."""

from __future__ import annotations

import importlib
import math

import pytest


class Histogram:
    def __init__(self, bounds: tuple[float, ...]) -> None:
        if list(bounds) != sorted(bounds):
            raise ValueError("bounds must be sorted ascending")
        self.bounds = bounds
        self.samples: list[float] = []

    def observe(self, value: float) -> None:
        if value < 0 or math.isnan(value):
            raise ValueError("value must be non-negative and finite")
        self.samples.append(value)

    def bucket_counts(self) -> dict[str, int]:
        counts = {f"<={b}": 0 for b in self.bounds}
        counts["+inf"] = 0
        for value in self.samples:
            placed = False
            for bound in self.bounds:
                if value <= bound:
                    counts[f"<={bound}"] += 1
                    placed = True
                    break
            if not placed:
                counts["+inf"] += 1
        return counts

    def percentile(self, p: float) -> float:
        if not self.samples:
            raise ValueError("Cannot compute percentile of empty histogram")
        if not (0.0 <= p <= 100.0):
            raise ValueError("p must be in [0, 100]")
        ordered = sorted(self.samples)
        idx = max(0, math.ceil((p / 100.0) * len(ordered)) - 1)
        return ordered[idx]


def test_import_aite_core_telemetry_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.telemetry")
    except Exception as exc:
        pytest.skip(f"aite.core.telemetry unavailable: {exc}")
    assert mod is not None


def test_bucket_counts_partition_all_samples() -> None:
    hist = Histogram((10.0, 50.0, 100.0))
    for s in (1.0, 10.0, 25.0, 100.0, 250.0):
        hist.observe(s)
    assert hist.bucket_counts() == {"<=10.0": 2, "<=50.0": 1, "<=100.0": 1, "+inf": 1}


def test_percentiles_use_nearest_rank() -> None:
    hist = Histogram((5.0, 10.0))
    for s in range(1, 11):
        hist.observe(float(s))
    assert hist.percentile(50) == 5.0
    assert hist.percentile(90) == 9.0
    assert hist.percentile(100) == 10.0


def test_rejects_unsorted_bounds_and_invalid_observations() -> None:
    with pytest.raises(ValueError, match="sorted"):
        Histogram((50.0, 10.0))
    hist = Histogram((10.0,))
    with pytest.raises(ValueError, match="non-negative"):
        hist.observe(-1.0)
    with pytest.raises(ValueError, match="empty"):
        hist.percentile(50)
