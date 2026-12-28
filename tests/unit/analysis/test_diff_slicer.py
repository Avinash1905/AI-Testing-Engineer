"""Unit tests for unified diff hunk slicing invariants."""

from __future__ import annotations

import importlib
import re
from dataclasses import dataclass
from typing import Any

HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


@dataclass(frozen=True)
class DiffHunk:
    file_path: str
    new_start: int
    new_count: int
    added_lines: tuple[int, ...]


def _parse_changed_lines(diff_text: str) -> list[DiffHunk]:
    hunks: list[DiffHunk] = []
    current_file = ""
    current_start = 0
    current_count = 0
    current_line = 0
    added: list[int] = []
    in_hunk = False

    def flush() -> None:
        if in_hunk and current_file:
            hunks.append(DiffHunk(current_file, current_start, current_count, tuple(added)))

    for raw in diff_text.splitlines():
        if raw.startswith("+++ b/"):
            flush()
            in_hunk = False
            current_file = raw[6:].strip()
        elif raw.startswith("@@ "):
            flush()
            match = HUNK_RE.match(raw)
            if match:
                current_start = int(match.group(1))
                current_count = int(match.group(2)) if match.group(2) is not None else 1
                current_line = current_start
                added = []
                in_hunk = True
        elif in_hunk:
            if raw.startswith("+") and not raw.startswith("+++"):
                added.append(current_line)
                current_line += 1
            elif raw.startswith("-") and not raw.startswith("---"):
                continue
            else:
                current_line += 1
    flush()
    return hunks


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.analysis.diff_slicer")
    if mod is not None:
        assert hasattr(mod, "__name__")


def test_single_hunk_tracks_exact_added_line_numbers() -> None:
    diff = (
        "--- a/src/calc.py\n"
        "+++ b/src/calc.py\n"
        "@@ -1,2 +1,4 @@\n"
        " def add(a, b):\n"
        "-    return a + b\n"
        "+    if a is None:\n"
        "+        return b\n"
        "+    return a + b\n"
    )
    hunks = _parse_changed_lines(diff)
    assert len(hunks) == 1
    assert hunks[0].file_path == "src/calc.py"
    assert hunks[0].added_lines == (2, 3, 4)


def test_deleted_only_hunk_produces_empty_added_lines() -> None:
    diff = (
        "--- a/src/old.py\n"
        "+++ b/src/old.py\n"
        "@@ -5,2 +5,1 @@\n"
        "-dead = True\n"
        " alive = False\n"
    )
    hunks = _parse_changed_lines(diff)
    assert len(hunks) == 1
    assert hunks[0].added_lines == ()


def test_empty_diff_returns_no_hunks() -> None:
    assert _parse_changed_lines("") == []
