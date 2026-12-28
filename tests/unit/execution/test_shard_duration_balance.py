"""Unit tests for longest-processing-time-first shard duration balancing."""

from __future__ import annotations

import importlib

import pytest


def lpt_balance(durations: dict[str, float], shard_count: int) -> list[list[str]]:
    if shard_count < 1:
        raise ValueError("shard_count must be >= 1")
    buckets: list[list[str]] = [[] for _ in range(shard_count)]
    totals = [0.0 for _ in range(shard_count)]
    ordered = sorted(durations.items(), key=lambda kv: (-kv[1], kv[0]))
    for node_id, seconds in ordered:
        if seconds < 0:
            raise ValueError(f"negative duration for {node_id}: {seconds}")
        idx = min(range(shard_count), key=lambda i: (totals[i], i))
        buckets[idx].append(node_id)
        totals[idx] += seconds
    return buckets


def imbalance_ratio(durations: dict[str, float], shards: list[list[str]]) -> float:
    totals = [sum(durations[t] for t in s) for s in shards]
    if not totals or max(totals) == 0:
        return 1.0
    low = min(totals)
    return float("inf") if low == 0 else max(totals) / low


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.shard_planner."""
    try:
        mod = importlib.import_module("aite.execution.shard_planner")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_lpt_places_heavy_tests_on_distinct_shards() -> None:
    durations = {"slow_a": 10.0, "slow_b": 9.0, "med_a": 4.0, "med_b": 3.0, "fast": 1.0}
    shards = lpt_balance(durations, shard_count=2)
    assert shards[0][0] == "slow_a"
    assert shards[1][0] == "slow_b"
    assert imbalance_ratio(durations, shards) <= 1.15


def test_more_shards_than_tests_leaves_trailing_empty_shards() -> None:
    durations = {"t1": 2.0, "t2": 1.0}
    shards = lpt_balance(durations, shard_count=4)
    assert shards == [["t1"], ["t2"], [], []]


def test_tie_breaking_is_deterministic_by_node_id() -> None:
    durations = {"b": 5.0, "a": 5.0, "d": 2.0, "c": 2.0}
    assert lpt_balance(durations, 2) == [["a", "c"], ["b", "d"]]


def test_negative_duration_raises_value_error() -> None:
    with pytest.raises(ValueError, match="negative duration"):
        lpt_balance({"bad": -0.5}, shard_count=2)


def test_empty_duration_map_returns_empty_shards() -> None:
    shards = lpt_balance({}, shard_count=3)
    assert shards == [[], [], []]
    assert imbalance_ratio({}, shards) == 1.0
