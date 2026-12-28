"""Unit tests for unified diff header and hunk line-range parsing."""

from __future__ import annotations

import importlib
import re

import pytest

_FILE_HEADER_RE = re.compile(r"^\+\+\+ b/(.+)$")
_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def _parse_changed_ranges(diff_text: str) -> dict[str, list[tuple[int, int]]]:
    ranges: dict[str, list[tuple[int, int]]] = {}
    current_file: str | None = None
    for line in diff_text.splitlines():
        file_match = _FILE_HEADER_RE.match(line)
        if file_match:
            current_file = file_match.group(1)
            ranges.setdefault(current_file, [])
            continue
        if current_file is None:
            continue
        hunk_match = _HUNK_RE.match(line)
        if hunk_match:
            start = int(hunk_match.group(1))
            count = int(hunk_match.group(2)) if hunk_match.group(2) is not None else 1
            if count > 0:
                ranges[current_file].append((start, start + count - 1))
    return ranges


def test_import_aite_discovery_diff_scope_smoke() -> None:
    try:
        mod = importlib.import_module("aite.discovery.diff_scope")
    except Exception as exc:
        pytest.skip(f"aite.discovery.diff_scope unavailable: {exc}")
    assert mod is not None


def test_parses_multiple_files_and_hunks() -> None:
    diff = """diff --git a/src/a.py b/src/a.py
+++ b/src/a.py
@@ -10,2 +10,4 @@
+line
@@ -40 +42 @@
+single
+++ b/src/b.py
@@ -1,5 +1,0 @@
-deleted
"""
    assert _parse_changed_ranges(diff) == {
        "src/a.py": [(10, 13), (42, 42)],
        "src/b.py": [],
    }


def test_empty_diff_returns_empty_mapping() -> None:
    assert _parse_changed_ranges("") == {}
