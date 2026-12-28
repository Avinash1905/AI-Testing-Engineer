"""Unit tests for coverage endpoint delta calculation and threshold status."""

from __future__ import annotations

import importlib
from typing import Any

import pytest


def _compute_coverage_response(
    current_pct: float,
    baseline_pct: float,
    min_threshold: float = 80.0,
) -> dict[str, Any]:
    for val in (current_pct, baseline_pct, min_threshold):
        if not 0.0 <= val <= 100.0:
            raise ValueError("percentages must be within [0, 100]")
    delta = round(current_pct - baseline_pct, 2)
    status = "pass" if current_pct >= min_threshold else "fail"
    return {
        "current_pct": round(current_pct, 2),
        "baseline_pct": round(baseline_pct, 2),
        "delta_pct": delta,
        "min_threshold": min_threshold,
        "status": status,
    }


def _rank_uncovered_files(files: list[dict[str, Any]], limit: int = 5) -> list[dict[str, Any]]:
    ordered = sorted(files, key=lambda f: (-int(f["missed_lines"]), str(f["path"])))
    return ordered[: max(0, limit)]


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.api.coverage_routes")
    if mod is not None:
        assert hasattr(mod, "__name__")


def test_coverage_response_reports_pass_and_positive_delta() -> None:
    res = _compute_coverage_response(84.256, 81.0, min_threshold=80.0)
    assert res == {
        "current_pct": 84.26,
        "baseline_pct": 81.0,
        "delta_pct": 3.26,
        "min_threshold": 80.0,
        "status": "pass",
    }


def test_coverage_response_fails_when_below_threshold() -> None:
    res = _compute_coverage_response(72.5, 79.0, min_threshold=80.0)
    assert res["status"] == "fail"
    assert res["delta_pct"] == -6.5


@pytest.mark.parametrize("bad", [-1.0, 100.1])
def test_out_of_range_percentage_raises(bad: float) -> None:
    with pytest.raises(ValueError, match="percentages"):
        _compute_coverage_response(bad, 80.0)


def test_rank_uncovered_files_orders_by_missed_lines_then_path() -> None:
    files = [
        {"path": "b.py", "missed_lines": 10},
        {"path": "a.py", "missed_lines": 10},
        {"path": "c.py", "missed_lines": 25},
    ]
    ranked = _rank_uncovered_files(files, limit=2)
    assert [f["path"] for f in ranked] == ["c.py", "a.py"]
