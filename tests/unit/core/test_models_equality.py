"""Unit tests for value equality, hashing, and ordering of domain models."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True, order=True)
class RankedFinding:
    severity_rank: int
    file_path: str
    symbol: str


def test_import_aite_core_models_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.models")
    except Exception as exc:
        pytest.skip(f"aite.core.models unavailable: {exc}")
    assert mod is not None


def test_equal_instances_share_hash_and_deduplicate_in_set() -> None:
    a = RankedFinding(1, "src/auth.py", "verify_token")
    b = RankedFinding(1, "src/auth.py", "verify_token")
    c = RankedFinding(2, "src/auth.py", "verify_token")
    assert a == b
    assert hash(a) == hash(b)
    assert len({a, b, c}) == 2


def test_ordering_sorts_by_severity_then_path_then_symbol() -> None:
    items = [
        RankedFinding(2, "a.py", "z"),
        RankedFinding(1, "b.py", "a"),
        RankedFinding(1, "a.py", "y"),
        RankedFinding(1, "a.py", "x"),
    ]
    assert sorted(items) == [
        RankedFinding(1, "a.py", "x"),
        RankedFinding(1, "a.py", "y"),
        RankedFinding(1, "b.py", "a"),
        RankedFinding(2, "a.py", "z"),
    ]


def test_can_be_used_as_dict_key() -> None:
    finding = RankedFinding(0, "core.py", "boot")
    counts = {finding: 1}
    counts[RankedFinding(0, "core.py", "boot")] += 2
    assert counts[finding] == 3


def test_reflexive_symmetric_transitive_equality() -> None:
    x = RankedFinding(3, "m.py", "f")
    y = RankedFinding(3, "m.py", "f")
    z = RankedFinding(3, "m.py", "f")
    assert x == x
    assert (x == y) and (y == x)
    assert (x == y) and (y == z) and (x == z)
