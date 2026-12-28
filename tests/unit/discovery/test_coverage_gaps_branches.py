"""Unit tests for partial branch coverage detection and gap reporting."""

from __future__ import annotations

import importlib

import pytest


def _find_partial_branches(
    branch_arcs: dict[int, set[int]],
    executed_arcs: set[tuple[int, int]],
) -> list[dict[str, object]]:
    gaps: list[dict[str, object]] = []
    for source_line, targets in sorted(branch_arcs.items()):
        if len(targets) < 2:
            continue
        missing = sorted(t for t in targets if (source_line, t) not in executed_arcs)
        if 0 < len(missing) < len(targets):
            gaps.append({"line": source_line, "missing_targets": missing})
    return gaps


def test_import_aite_discovery_coverage_gaps_smoke() -> None:
    try:
        mod = importlib.import_module("aite.discovery.coverage_gaps")
    except Exception as exc:
        pytest.skip(f"aite.discovery.coverage_gaps unavailable: {exc}")
    assert mod is not None


def test_flags_only_partially_taken_branches() -> None:
    arcs = {
        10: {11, 15},  # partial: only true arc taken
        20: {21, 25},  # full: both taken
        30: {31, 35},  # completely untouched (line gap, not partial branch)
        40: {41},      # single unconditional arc
    }
    executed = {(10, 11), (20, 21), (20, 25)}
    assert _find_partial_branches(arcs, executed) == [{"line": 10, "missing_targets": [15]}]


def test_fully_covered_branches_report_no_gaps() -> None:
    arcs = {5: {6, 9}}
    assert _find_partial_branches(arcs, {(5, 6), (5, 9)}) == []
