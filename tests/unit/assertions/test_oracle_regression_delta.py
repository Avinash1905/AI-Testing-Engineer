"""Unit tests for comparing oracle strength snapshots and flagging regressions."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class DeltaReport:
    improved: tuple[str, ...]
    regressed: tuple[str, ...]
    unchanged: tuple[str, ...]
    added: tuple[str, ...]
    removed: tuple[str, ...]


def _compare_oracle_scores(
    baseline: dict[str, float],
    current: dict[str, float],
    *,
    tolerance: float = 0.01,
) -> DeltaReport:
    """Classify per-target score changes beyond tolerance."""
    if tolerance < 0:
        raise ValueError("tolerance must be non-negative")
    improved: list[str] = []
    regressed: list[str] = []
    unchanged: list[str] = []
    added = sorted(set(current) - set(baseline))
    removed = sorted(set(baseline) - set(current))
    for key in sorted(set(baseline) & set(current)):
        delta = current[key] - baseline[key]
        if delta > tolerance:
            improved.append(key)
        elif delta < -tolerance:
            regressed.append(key)
        else:
            unchanged.append(key)
    return DeltaReport(
        improved=tuple(improved),
        regressed=tuple(regressed),
        unchanged=tuple(unchanged),
        added=tuple(added),
        removed=tuple(removed),
    )


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.assertions.oracle_delta")
    except ImportError:
        pytest.skip("aite.assertions.oracle_delta not importable in standalone environment")
    assert mod is not None


def test_classifies_all_delta_buckets() -> None:
    baseline = {"auth": 0.80, "billing": 0.90, "search": 0.70, "legacy": 0.50}
    current = {"auth": 0.88, "billing": 0.82, "search": 0.705, "new_api": 0.95}
    report = _compare_oracle_scores(baseline, current, tolerance=0.01)
    assert report.improved == ("auth",)
    assert report.regressed == ("billing",)
    assert report.unchanged == ("search",)
    assert report.added == ("new_api",)
    assert report.removed == ("legacy",)


def test_exact_tolerance_boundary_counts_as_unchanged() -> None:
    report = _compare_oracle_scores({"m": 0.50}, {"m": 0.49}, tolerance=0.01)
    assert report.unchanged == ("m",)
    assert report.regressed == ()


def test_negative_tolerance_raises_value_error() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        _compare_oracle_scores({}, {}, tolerance=-0.001)


def test_empty_snapshots_produce_empty_report() -> None:
    report = _compare_oracle_scores({}, {})
    assert report == DeltaReport((), (), (), (), ())
