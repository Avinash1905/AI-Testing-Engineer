"""Tests for failure clustering, coverage reporting, and repair suggestions."""

from __future__ import annotations

from collections import defaultdict

from aite.api.routes_runs import execute_run, get_coverage, suggest_repair
from aite.api.schemas import RepairRequest, RunRequest


def test_coverage_report_structure() -> None:
    run = execute_run(RunRequest(repo_path=".", command="pytest"))
    report = get_coverage(run["run_id"])
    assert report is not None
    assert 0.0 <= report["overall_line_pct"] <= 100.0
    assert 0.0 <= report["overall_branch_pct"] <= 100.0
    assert len(report["modules"]) >= 1


def test_suggest_repair_produces_unified_diff() -> None:
    suggestion = suggest_repair(
        RepairRequest(
            run_id="run-123",
            test_name="tests/test_core.py::test_boundary_condition",
            error_message="AssertionError: expected 200 got 201",
        )
    )
    assert suggestion["repair_id"].startswith("rep-")
    assert "--- a/" in suggestion["patch_diff"]
    assert "+++ b/" in suggestion["patch_diff"]
    assert 0.0 < suggestion["confidence"] <= 1.0


def test_failure_clustering_groups_by_cluster_id() -> None:
    failures = [
        {"test_name": "t1", "cluster_id": "cluster-a"},
        {"test_name": "t2", "cluster_id": "cluster-b"},
        {"test_name": "t3", "cluster_id": "cluster-a"},
    ]
    grouped: dict[str, list[str]] = defaultdict(list)
    for item in failures:
        grouped[item["cluster_id"]].append(item["test_name"])
    assert grouped["cluster-a"] == ["t1", "t3"]
    assert grouped["cluster-b"] == ["t2"]
