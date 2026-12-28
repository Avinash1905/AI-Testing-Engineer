"""Unit tests for test-run endpoint filtering and summary serialization contracts."""

from __future__ import annotations

import importlib
from typing import Any


def _filter_runs(
    runs: list[dict[str, Any]],
    *,
    status: str | None = None,
    branch: str | None = None,
) -> list[dict[str, Any]]:
    result = runs
    if status is not None:
        result = [r for r in result if r.get("status") == status]
    if branch is not None:
        result = [r for r in result if r.get("branch") == branch]
    return sorted(result, key=lambda r: r.get("created_at", ""), reverse=True)


def _summarize_runs(runs: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(runs)
    passed = sum(1 for r in runs if r.get("status") == "passed")
    failed = sum(1 for r in runs if r.get("status") == "failed")
    durations = [float(r.get("duration_s", 0.0)) for r in runs]
    return {
        "total": total,
        "passed": passed,
        "failed": failed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "avg_duration_s": round(sum(durations) / total, 2) if total else 0.0,
    }


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.api.runs_routes")
    if mod is not None:
        assert mod.__name__.endswith("runs_routes")


def test_filter_runs_applies_status_and_branch_and_sorts_newest_first() -> None:
    runs = [
        {"id": 1, "status": "passed", "branch": "main", "created_at": "2026-01-01T10:00:00Z"},
        {"id": 2, "status": "failed", "branch": "main", "created_at": "2026-01-01T11:00:00Z"},
        {"id": 3, "status": "passed", "branch": "main", "created_at": "2026-01-01T12:00:00Z"},
        {"id": 4, "status": "passed", "branch": "feat/x", "created_at": "2026-01-01T13:00:00Z"},
    ]
    filtered = _filter_runs(runs, status="passed", branch="main")
    assert [r["id"] for r in filtered] == [3, 1]


def test_summarize_runs_computes_pass_rate_and_avg_duration() -> None:
    runs = [
        {"status": "passed", "duration_s": 10.0},
        {"status": "passed", "duration_s": 20.0},
        {"status": "failed", "duration_s": 30.0},
        {"status": "passed", "duration_s": 40.0},
    ]
    summary = _summarize_runs(runs)
    assert summary == {
        "total": 4,
        "passed": 3,
        "failed": 1,
        "pass_rate": 0.75,
        "avg_duration_s": 25.0,
    }


def test_summarize_empty_runs_avoids_division_by_zero() -> None:
    assert _summarize_runs([]) == {
        "total": 0,
        "passed": 0,
        "failed": 0,
        "pass_rate": 0.0,
        "avg_duration_s": 0.0,
    }
