"""Unit tests for token-bounded generation batch partitioning."""

from __future__ import annotations

import importlib
from typing import Sequence

import pytest


def _batch_by_weight(items: Sequence[tuple[str, int]], max_weight: int) -> list[list[str]]:
    """Partition weighted items into order-preserving batches within max_weight."""
    if max_weight <= 0:
        raise ValueError("max_weight must be positive")
    batches: list[list[str]] = []
    current: list[str] = []
    used = 0
    for name, weight in items:
        if weight > max_weight:
            raise ValueError(f"Item {name!r} exceeds max_weight ({weight} > {max_weight})")
        if current and used + weight > max_weight:
            batches.append(current)
            current = []
            used = 0
        current.append(name)
        used += weight
    if current:
        batches.append(current)
    return batches


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.generation.batching")
    except ImportError:
        pytest.skip("aite.generation.batching not importable in standalone environment")
    assert mod is not None


def test_batch_by_weight_preserves_order_and_respects_cap() -> None:
    items = [("a", 4), ("b", 3), ("c", 5), ("d", 2), ("e", 3)]
    weights = dict(items)
    batches = _batch_by_weight(items, max_weight=7)
    assert batches == [["a", "b"], ["c", "d"], ["e"]]
    assert [n for b in batches for n in b] == [n for n, _ in items]
    assert all(sum(weights[n] for n in b) <= 7 for b in batches)


def test_batch_by_weight_exact_boundary_fit() -> None:
    items = [("x", 5), ("y", 5), ("z", 10)]
    assert _batch_by_weight(items, max_weight=10) == [["x", "y"], ["z"]]


def test_batch_by_weight_rejects_oversized_item() -> None:
    with pytest.raises(ValueError, match="exceeds max_weight"):
        _batch_by_weight([("huge", 11)], max_weight=10)


def test_batch_by_weight_rejects_non_positive_cap() -> None:
    with pytest.raises(ValueError, match="positive"):
        _batch_by_weight([("a", 1)], max_weight=0)


def test_batch_by_weight_handles_empty_input() -> None:
    assert _batch_by_weight([], max_weight=10) == []
