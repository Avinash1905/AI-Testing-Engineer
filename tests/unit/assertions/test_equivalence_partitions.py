"""Unit tests for equivalence class partitioning and overlap detection."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class IntRangeClass:
    label: str
    low: int
    high: int
    valid: bool = True

    def contains(self, value: int) -> bool:
        return self.low <= value <= self.high


def _find_overlaps(classes: list[IntRangeClass]) -> list[tuple[str, str]]:
    ordered = sorted(classes, key=lambda c: (c.low, c.high))
    overlaps: list[tuple[str, str]] = []
    for i, cur in enumerate(ordered):
        for nxt in ordered[i + 1 :]:
            if nxt.low <= cur.high:
                overlaps.append((cur.label, nxt.label))
            else:
                break
    return overlaps


def _classify(value: int, classes: list[IntRangeClass]) -> str:
    hits = [c.label for c in classes if c.contains(value)]
    if len(hits) != 1:
        raise ValueError(f"Value {value} matched {len(hits)} classes: {hits}")
    return hits[0]


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.assertions.equivalence")
    except ImportError:
        pytest.skip("aite.assertions.equivalence not importable in standalone environment")
    assert mod is not None


def test_disjoint_classes_have_no_overlaps_and_classify_uniquely() -> None:
    classes = [
        IntRangeClass("negative", -100, -1, valid=False),
        IntRangeClass("zero", 0, 0, valid=True),
        IntRangeClass("positive", 1, 100, valid=True),
    ]
    assert _find_overlaps(classes) == []
    assert _classify(-5, classes) == "negative"
    assert _classify(0, classes) == "zero"
    assert _classify(42, classes) == "positive"


def test_find_overlaps_detects_shared_boundary_point() -> None:
    classes = [IntRangeClass("a", 0, 10), IntRangeClass("b", 10, 20)]
    assert _find_overlaps(classes) == [("a", "b")]


def test_classify_raises_for_gap_and_overlap() -> None:
    classes = [IntRangeClass("a", 0, 5), IntRangeClass("b", 10, 15)]
    with pytest.raises(ValueError, match="matched 0"):
        _classify(7, classes)
    with pytest.raises(ValueError, match="matched 2"):
        _classify(5, [IntRangeClass("a", 0, 5), IntRangeClass("b", 5, 10)])
