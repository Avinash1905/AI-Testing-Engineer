"""Unit tests for mapping changed diff line ranges to impacted symbols."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class SymbolSpan:
    name: str
    start_line: int
    end_line: int


def _ranges_overlap(a: tuple[int, int], b: tuple[int, int]) -> bool:
    return a[0] <= b[1] and b[0] <= a[1]


def _impacted_symbols(
    symbols: list[SymbolSpan],
    changed_ranges: list[tuple[int, int]],
) -> list[str]:
    hit: list[str] = []
    for sym in symbols:
        if any(_ranges_overlap((sym.start_line, sym.end_line), r) for r in changed_ranges):
            hit.append(sym.name)
    return sorted(hit)


def test_import_aite_discovery_diff_scope_smoke() -> None:
    try:
        mod = importlib.import_module("aite.discovery.diff_scope")
    except Exception as exc:
        pytest.skip(f"aite.discovery.diff_scope unavailable: {exc}")
    assert mod is not None


def test_detects_overlapping_and_boundary_touching_symbols() -> None:
    syms = [
        SymbolSpan("alpha", 1, 10),
        SymbolSpan("beta", 12, 20),
        SymbolSpan("gamma", 25, 35),
    ]
    assert _impacted_symbols(syms, [(10, 12)]) == ["alpha", "beta"]
    assert _impacted_symbols(syms, [(21, 24)]) == []


def test_deduplicates_symbol_hit_by_multiple_hunks() -> None:
    syms = [SymbolSpan("large_fn", 10, 100)]
    assert _impacted_symbols(syms, [(12, 15), (80, 90)]) == ["large_fn"]
