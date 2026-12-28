"""Tests for test execution runs, sharding, and flake tracking."""

from __future__ import annotations

from aite.api.routes_runs import execute_run, get_coverage, get_run, list_flaky_tests, list_runs
from aite.api.schemas import RunRequest
from aite.eval.metrics import flake_rate


def test_execute_run_sharding_reduces_duration() -> None:
    single = execute_run(RunRequest(repo_path=".", command="pytest", shards=1, retries=1))
    sharded = execute_run(RunRequest(repo_path=".", command="pytest", shards=4, retries=1))
    assert sharded["duration_ms"] < single["duration_ms"]
    assert get_run(sharded["run_id"]) == sharded
    assert get_coverage(sharded["run_id"]) is not None


def test_execute_run_captures_failures() -> None:
    result = execute_run(RunRequest(repo_path=".", command="pytest --fail-demo", shards=1))
    assert result["status"] == "failed"
    assert result["failed"] == 1
    assert len(result["failures"]) == 1


def test_list_runs_returns_newest_first() -> None:
    first = execute_run(RunRequest(repo_path=".", command="pytest"))
    second = execute_run(RunRequest(repo_path=".", command="pytest"))
    recent = list_runs(limit=5)
    ids = [r["run_id"] for r in recent]
    assert ids.index(second["run_id"]) < ids.index(first["run_id"])


def test_flake_rate_calculations() -> None:
    assert flake_rate([]) == 0.0
    assert flake_rate([True]) == 0.0
    assert flake_rate([True, True, True]) == 0.0
    assert flake_rate([True, False, True, False]) == 1.0
    assert len(list_flaky_tests()) >= 1
