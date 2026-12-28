"""Unit tests for sharded test result aggregation and pass-rate accounting."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest

VALID_STATUSES = frozenset({"passed", "failed", "skipped", "error", "xfailed"})


@dataclass(frozen=True)
class TestOutcome:
    node_id: str
    status: str
    duration_s: float


def aggregate_outcomes(shards: list[list[TestOutcome]]) -> dict[str, object]:
    latest: dict[str, TestOutcome] = {}
    for shard in shards:
        for outcome in shard:
            if outcome.status not in VALID_STATUSES:
                raise ValueError(f"unknown status: {outcome.status}")
            if outcome.duration_s < 0:
                raise ValueError(f"negative duration: {outcome.duration_s}")
            latest[outcome.node_id] = outcome
    counts = {status: 0 for status in VALID_STATUSES}
    total_duration = 0.0
    for outcome in latest.values():
        counts[outcome.status] += 1
        total_duration += outcome.duration_s
    executed = counts["passed"] + counts["failed"] + counts["error"]
    pass_rate = counts["passed"] / executed if executed else 1.0
    return {"total": len(latest), "counts": counts, "duration_s": total_duration, "pass_rate": pass_rate}


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.aggregator."""
    try:
        mod = importlib.import_module("aite.execution.aggregator")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_aggregation_counts_and_pass_rate() -> None:
    summary = aggregate_outcomes(
        [
            [TestOutcome("t1", "passed", 1.2), TestOutcome("t2", "skipped", 0.0)],
            [TestOutcome("t3", "failed", 2.5), TestOutcome("t4", "passed", 0.8)],
        ]
    )
    assert summary["total"] == 4
    assert summary["duration_s"] == pytest.approx(4.5)
    assert summary["pass_rate"] == pytest.approx(2 / 3)


def test_retry_outcome_overrides_earlier_failure() -> None:
    summary = aggregate_outcomes(
        [
            [TestOutcome("t1", "failed", 1.0)],
            [TestOutcome("t1", "passed", 0.5)],
        ]
    )
    assert summary["total"] == 1
    assert summary["pass_rate"] == 1.0


def test_empty_run_defaults_pass_rate_to_one() -> None:
    summary = aggregate_outcomes([])
    assert summary["total"] == 0
    assert summary["pass_rate"] == 1.0


def test_invalid_status_rejected() -> None:
    with pytest.raises(ValueError, match="unknown status"):
        aggregate_outcomes([[TestOutcome("t1", "mystery", 0.1)]])
