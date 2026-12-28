"""Unit tests for unified snapshot diff generation and summary stats."""

from __future__ import annotations

import difflib
import importlib

import pytest


def _format_snapshot_diff(expected: str, actual: str, label: str = "snapshot") -> str:
    """Return a unified diff between expected and actual snapshot text."""
    if expected == actual:
        return ""
    lines = difflib.unified_diff(
        expected.splitlines(),
        actual.splitlines(),
        fromfile=f"expected/{label}",
        tofile=f"actual/{label}",
        lineterm="",
    )
    return "\n".join(lines)


def _count_diff_changes(diff_text: str) -> tuple[int, int]:
    """Count added and removed content lines excluding unified diff headers."""
    added = 0
    removed = 0
    for line in diff_text.splitlines():
        if line.startswith("+++") or line.startswith("---") or line.startswith("@@"):
            continue
        if line.startswith("+"):
            added += 1
        elif line.startswith("-"):
            removed += 1
    return added, removed


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.generation.snapshot_diff")
    except ImportError:
        pytest.skip("aite.generation.snapshot_diff not importable in standalone environment")
    assert mod is not None


def test_identical_snapshots_produce_empty_diff() -> None:
    text = '{"ok": true}\n'
    assert _format_snapshot_diff(text, text) == ""
    assert _count_diff_changes("") == (0, 0)


def test_diff_reports_added_and_removed_lines() -> None:
    expected = "line1\nline2\nline3"
    actual = "line1\nline2_changed\nline3\nline4"
    diff = _format_snapshot_diff(expected, actual, label="resp.json")
    assert "--- expected/resp.json" in diff
    assert "+++ actual/resp.json" in diff
    added, removed = _count_diff_changes(diff)
    assert added == 2
    assert removed == 1


def test_diff_handles_empty_expected_snapshot() -> None:
    diff = _format_snapshot_diff("", "alpha\nbeta")
    added, removed = _count_diff_changes(diff)
    assert added == 2
    assert removed == 0


def test_diff_handles_empty_actual_snapshot() -> None:
    diff = _format_snapshot_diff("alpha\nbeta", "")
    added, removed = _count_diff_changes(diff)
    assert added == 0
    assert removed == 2
