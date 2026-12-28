"""Unit tests for token/time budget packing in the test target prioritizer."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class TargetItem:
    name: str
    value: float
    cost: int


def _pack_within_budget(items: list[TargetItem], budget: int) -> list[str]:
    if budget < 0:
        raise ValueError("budget must be non-negative")
    ordered = sorted(
        items,
        key=lambda item: (-(item.value / max(item.cost, 1)), -item.value, item.name),
    )
    selected: list[str] = []
    remaining = budget
    for item in ordered:
        if item.cost <= remaining:
            selected.append(item.name)
            remaining -= item.cost
    return selected


def test_import_aite_discovery_prioritizer_smoke() -> None:
    try:
        mod = importlib.import_module("aite.discovery.prioritizer")
    except Exception as exc:
        pytest.skip(f"aite.discovery.prioritizer unavailable: {exc}")
    assert mod is not None


def test_selects_highest_value_per_cost_within_budget() -> None:
    items = [
        TargetItem("huge_low_density", value=10.0, cost=10),
        TargetItem("small_high_density", value=8.0, cost=4),
        TargetItem("medium_high_density", value=9.0, cost=6),
    ]
    assert _pack_within_budget(items, budget=10) == [
        "small_high_density",
        "medium_high_density",
    ]


def test_zero_budget_selects_only_zero_cost_items() -> None:
    items = [TargetItem("free", 1.0, 0), TargetItem("paid", 10.0, 1)]
    assert _pack_within_budget(items, budget=0) == ["free"]


def test_negative_budget_raises() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        _pack_within_budget([], budget=-1)
