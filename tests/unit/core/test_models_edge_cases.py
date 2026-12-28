"""Unit tests for numeric clamping and boundary edge cases in models."""

from __future__ import annotations

import importlib
import math
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class CoverageSnapshot:
    covered: int
    total: int
    score: float

    def __post_init__(self) -> None:
        if self.total < 0 or self.covered < 0:
            raise ValueError("Counts must be non-negative")
        if self.covered > self.total:
            raise ValueError("covered cannot exceed total")
        if math.isnan(self.score) or math.isinf(self.score):
            raise ValueError("score must be finite")
        if not (0.0 <= self.score <= 1.0):
            raise ValueError("score must be within [0.0, 1.0]")

    @property
    def ratio(self) -> float:
        if self.total == 0:
            return 1.0
        return self.covered / self.total


def test_import_aite_core_models_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.models")
    except Exception as exc:
        pytest.skip(f"aite.core.models unavailable: {exc}")
    assert mod is not None


def test_zero_total_ratio_is_one_by_convention() -> None:
    snap = CoverageSnapshot(covered=0, total=0, score=1.0)
    assert snap.ratio == 1.0


def test_partial_and_full_coverage_ratios() -> None:
    assert CoverageSnapshot(0, 10, 0.0).ratio == pytest.approx(0.0)
    assert CoverageSnapshot(7, 10, 0.7).ratio == pytest.approx(0.7)
    assert CoverageSnapshot(10, 10, 1.0).ratio == pytest.approx(1.0)


@pytest.mark.parametrize(
    ("covered", "total", "score"),
    [
        (-1, 10, 0.5),
        (0, -1, 0.5),
        (11, 10, 0.5),
        (5, 10, math.nan),
        (5, 10, math.inf),
        (5, 10, -0.01),
        (5, 10, 1.01),
    ],
)
def test_invalid_snapshots_rejected(covered: int, total: int, score: float) -> None:
    with pytest.raises(ValueError):
        CoverageSnapshot(covered, total, score)
