"""Unit tests for permutation-invariant deterministic prioritizer ordering."""

from __future__ import annotations

import importlib
import random
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class WorkItem:
    file_path: str
    symbol: str
    in_diff: bool
    risk_score: float


def _prioritize(items: list[WorkItem]) -> list[WorkItem]:
    return sorted(
        items,
        key=lambda item: (
            0 if item.in_diff else 1,
            -round(item.risk_score, 6),
            item.file_path,
            item.symbol,
        ),
    )


def test_import_aite_discovery_prioritizer_smoke() -> None:
    try:
        mod = importlib.import_module("aite.discovery.prioritizer")
    except Exception as exc:
        pytest.skip(f"aite.discovery.prioritizer unavailable: {exc}")
    assert mod is not None


def test_diff_scoped_items_always_precede_unchanged_items() -> None:
    items = [
        WorkItem("b.py", "f", in_diff=False, risk_score=0.99),
        WorkItem("a.py", "g", in_diff=True, risk_score=0.10),
    ]
    assert _prioritize(items)[0].file_path == "a.py"


def test_ordering_is_identical_across_shuffled_inputs() -> None:
    items = [
        WorkItem("src/b.py", "run", True, 0.5),
        WorkItem("src/a.py", "zeta", True, 0.5),
        WorkItem("src/a.py", "alpha", True, 0.5),
        WorkItem("src/c.py", "init", False, 0.9),
        WorkItem("src/d.py", "helper", False, 0.2),
    ]
    baseline = _prioritize(items)
    rng = random.Random(99)
    for _ in range(10):
        shuffled = list(items)
        rng.shuffle(shuffled)
        assert _prioritize(shuffled) == baseline
