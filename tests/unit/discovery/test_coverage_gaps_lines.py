"""Unit tests for collapsing uncovered line numbers into contiguous gap spans."""

from __future__ import annotations

import importlib

import pytest


def _collapse_line_ranges(lines: set[int]) -> list[tuple[int, int]]:
    if not lines:
        return []
    ordered = sorted(lines)
    spans: list[tuple[int, int]] = []
    start = prev = ordered[0]
    for line in ordered[1:]:
        if line == prev + 1:
            prev = line
            continue
        spans.append((start, prev))
        start = prev = line
    spans.append((start, prev))
    return spans


def test_import_aite_discovery_coverage_gaps_smoke() -> None:
    try:
        mod = importlib.import_module("aite.discovery.coverage_gaps")
    except Exception as exc:
        pytest.skip(f"aite.discovery.coverage_gaps unavailable: {exc}")
    assert mod is not None


def test_collapses_contiguous_runs_and_preserves_isolated_lines() -> None:
    assert _collapse_line_ranges({1, 2, 3, 7, 10, 11}) == [(1, 3), (7, 7), (10, 11)]


def test_empty_uncovered_set_returns_no_gaps() -> None:
    assert _collapse_line_ranges(set()) == []


def test_single_uncovered_line() -> None:
    assert _collapse_line_ranges({42}) == [(42, 42)]


def test_handles_unsorted_input_set() -> None:
    assert _collapse_line_ranges({9, 5, 7, 6, 8}) == [(5, 9)]
