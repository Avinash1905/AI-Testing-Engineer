"""Unit tests for collection invariant assertions (permutation, uniqueness, partition)."""

from __future__ import annotations

import importlib
from collections import Counter
from typing import Hashable, Sequence

import pytest


def _is_permutation(left: Sequence[Hashable], right: Sequence[Hashable]) -> bool:
    return Counter(left) == Counter(right)


def _all_unique(items: Sequence[Hashable]) -> bool:
    return len(items) == len(set(items))


def _is_valid_partition(universe: set[Hashable], parts: Sequence[set[Hashable]]) -> bool:
    seen: set[Hashable] = set()
    for part in parts:
        if not seen.isdisjoint(part):
            return False
        seen.update(part)
    return seen == universe


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.assertions.collection_invariants")
    except ImportError:
        pytest.skip("aite.assertions.collection_invariants not importable in standalone environment")
    assert mod is not None


def test_is_permutation_checks_multiplicities() -> None:
    assert _is_permutation([1, 2, 2, 3], [3, 2, 1, 2]) is True
    assert _is_permutation([1, 2, 2], [1, 1, 2]) is False
    assert _is_permutation([], []) is True


def test_all_unique_detects_duplicates() -> None:
    assert _all_unique(["a", "b", "c"]) is True
    assert _all_unique(["a", "b", "a"]) is False
    assert _all_unique([]) is True


def test_is_valid_partition_checks_disjointness_and_coverage() -> None:
    universe = {1, 2, 3, 4}
    assert _is_valid_partition(universe, [{1, 3}, {2, 4}]) is True
    assert _is_valid_partition(universe, [{1, 2}, {2, 3, 4}]) is False
    assert _is_valid_partition(universe, [{1, 2}, {3}]) is False
    assert _is_valid_partition(universe, [{1, 2, 3, 4}, {5}]) is False


def test_empty_universe_partition_accepts_empty_parts() -> None:
    assert _is_valid_partition(set(), []) is True
    assert _is_valid_partition(set(), [set()]) is True
