"""Unit tests for representative sampling across equivalence partitions."""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Any

import pytest


@dataclass(frozen=True)
class EquivalenceClass:
    name: str
    valid: bool
    samples: tuple[Any, ...]


def _select_representatives(
    classes: list[EquivalenceClass],
    *,
    per_class: int = 1,
) -> list[dict[str, Any]]:
    """Select up to per_class representatives from every equivalence class."""
    if per_class <= 0:
        raise ValueError("per_class must be positive")
    selected: list[dict[str, Any]] = []
    for eq in classes:
        if not eq.samples:
            raise ValueError(f"Equivalence class {eq.name!r} has no samples")
        for sample in eq.samples[:per_class]:
            selected.append({"class": eq.name, "valid": eq.valid, "value": sample})
    return selected


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.assertions.partition_sampling")
    except ImportError:
        pytest.skip("aite.assertions.partition_sampling not importable in standalone environment")
    assert mod is not None


def test_covers_every_valid_and_invalid_class() -> None:
    classes = [
        EquivalenceClass("empty", False, ("",)),
        EquivalenceClass("ascii", True, ("hello", "world")),
        EquivalenceClass("too_long", False, ("a" * 300,)),
    ]
    picked = _select_representatives(classes, per_class=1)
    assert [p["class"] for p in picked] == ["empty", "ascii", "too_long"]
    assert sum(1 for p in picked if p["valid"]) == 1
    assert sum(1 for p in picked if not p["valid"]) == 2


def test_per_class_caps_at_available_samples() -> None:
    classes = [EquivalenceClass("single", True, (1,)), EquivalenceClass("triple", True, (1, 2, 3))]
    picked = _select_representatives(classes, per_class=2)
    assert [p["value"] for p in picked] == [1, 1, 2]


def test_rejects_empty_class_and_non_positive_quota() -> None:
    with pytest.raises(ValueError, match="no samples"):
        _select_representatives([EquivalenceClass("blank", False, ())])
    with pytest.raises(ValueError, match="positive"):
        _select_representatives([], per_class=0)


def test_empty_class_list_returns_empty() -> None:
    assert _select_representatives([], per_class=2) == []
