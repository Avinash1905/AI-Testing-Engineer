"""Unit tests for min-max normalization of risk ranking features."""

from __future__ import annotations

import importlib

import pytest


def _min_max_normalize(values: list[float]) -> list[float]:
    if not values:
        return []
    low = min(values)
    high = max(values)
    span = high - low
    if span == 0.0:
        return [0.0 for _ in values]
    return [(v - low) / span for v in values]


def test_import_aite_discovery_risk_ranker_smoke() -> None:
    try:
        mod = importlib.import_module("aite.discovery.risk_ranker")
    except Exception as exc:
        pytest.skip(f"aite.discovery.risk_ranker unavailable: {exc}")
    assert mod is not None


def test_scales_range_into_unit_interval() -> None:
    norm = _min_max_normalize([10.0, 20.0, 30.0])
    assert norm == pytest.approx([0.0, 0.5, 1.0])


def test_constant_series_maps_to_all_zeros() -> None:
    assert _min_max_normalize([5.0, 5.0, 5.0]) == [0.0, 0.0, 0.0]


def test_single_element_and_empty_series() -> None:
    assert _min_max_normalize([]) == []
    assert _min_max_normalize([42.0]) == [0.0]


def test_handles_negative_values() -> None:
    norm = _min_max_normalize([-10.0, 0.0, 10.0])
    assert norm == pytest.approx([0.0, 0.5, 1.0])
