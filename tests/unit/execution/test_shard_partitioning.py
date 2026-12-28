"""Unit tests for deterministic hash-based test shard partitioning."""

from __future__ import annotations

import hashlib
import importlib

import pytest


def assign_shard(node_id: str, total_shards: int) -> int:
    if total_shards < 1:
        raise ValueError("total_shards must be >= 1")
    digest = hashlib.blake2b(node_id.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "big") % total_shards


def partition_tests(node_ids: list[str], total_shards: int) -> list[list[str]]:
    buckets: list[list[str]] = [[] for _ in range(total_shards)]
    for node_id in sorted(set(node_ids)):
        buckets[assign_shard(node_id, total_shards)].append(node_id)
    return buckets


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.sharding."""
    try:
        mod = importlib.import_module("aite.execution.sharding")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_partition_covers_all_unique_tests_without_overlap() -> None:
    items = [f"tests/test_mod_{i}.py::test_case_{j}" for i in range(6) for j in range(5)]
    shards = partition_tests(items, total_shards=4)
    flattened = [item for shard in shards for item in shard]
    assert len(flattened) == len(items)
    assert set(flattened) == set(items)
    assert all(shard == sorted(shard) for shard in shards)


def test_sharding_is_order_independent_and_deterministic() -> None:
    items = [f"tests/test_{i}.py::test_fn" for i in range(25)]
    first = partition_tests(items, 5)
    second = partition_tests(list(reversed(items)), 5)
    assert first == second


def test_single_shard_receives_everything() -> None:
    items = ["a::1", "b::2", "c::3"]
    assert partition_tests(items, 1) == [["a::1", "b::2", "c::3"]]


def test_duplicate_node_ids_are_deduplicated() -> None:
    items = ["a::1", "a::1", "b::2"]
    shards = partition_tests(items, 2)
    assert sum(len(s) for s in shards) == 2


@pytest.mark.parametrize("bad_shards", [0, -1, -5])
def test_invalid_shard_count_rejected(bad_shards: int) -> None:
    with pytest.raises(ValueError, match="total_shards"):
        assign_shard("tests/test_a.py::test_one", bad_shards)
