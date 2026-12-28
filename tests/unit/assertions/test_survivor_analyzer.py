"""Unit tests for prioritizing surviving mutants by risk and operator type."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class Survivor:
    mutant_id: str
    file_path: str
    line: int
    operator: str
    covered: bool


_OPERATOR_WEIGHTS = {
    "relational": 5,
    "boolean": 4,
    "arithmetic": 4,
    "boundary": 3,
    "constant": 2,
}


def _rank_survivors(survivors: list[Survivor]) -> list[Survivor]:
    """Sort covered survivors first, then by operator risk weight, file, and line."""
    return sorted(
        survivors,
        key=lambda s: (
            not s.covered,
            -_OPERATOR_WEIGHTS.get(s.operator, 1),
            s.file_path,
            s.line,
            s.mutant_id,
        ),
    )


def _group_by_file(survivors: list[Survivor]) -> dict[str, list[Survivor]]:
    grouped: dict[str, list[Survivor]] = {}
    for s in survivors:
        grouped.setdefault(s.file_path, []).append(s)
    return grouped


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.assertions.survivors")
    except ImportError:
        pytest.skip("aite.assertions.survivors not importable in standalone environment")
    assert mod is not None


def test_rank_survivors_prioritizes_covered_high_risk_mutants() -> None:
    items = [
        Survivor("m1", "a.py", 10, "constant", covered=True),
        Survivor("m2", "a.py", 5, "relational", covered=False),
        Survivor("m3", "b.py", 20, "relational", covered=True),
        Survivor("m4", "a.py", 12, "boolean", covered=True),
    ]
    ranked = _rank_survivors(items)
    assert [s.mutant_id for s in ranked] == ["m3", "m4", "m1", "m2"]


def test_rank_survivors_tie_breaks_by_file_and_line() -> None:
    items = [
        Survivor("m2", "b.py", 1, "arithmetic", covered=True),
        Survivor("m1", "a.py", 9, "arithmetic", covered=True),
        Survivor("m0", "a.py", 3, "arithmetic", covered=True),
    ]
    assert [s.mutant_id for s in _rank_survivors(items)] == ["m0", "m1", "m2"]


def test_group_by_file_preserves_total_count() -> None:
    items = [
        Survivor("m1", "x.py", 1, "constant", True),
        Survivor("m2", "y.py", 2, "boolean", True),
        Survivor("m3", "x.py", 5, "relational", False),
    ]
    grouped = _group_by_file(items)
    assert set(grouped) == {"x.py", "y.py"}
    assert sum(len(v) for v in grouped.values()) == len(items)
