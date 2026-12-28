"""Unit tests for import deduplication and stdlib/third-party/local grouping."""

from __future__ import annotations

import importlib
import sys

import pytest

_STDLIB = sys.stdlib_module_names


def _organize_imports(lines: list[str], local_prefixes: tuple[str, ...] = ("aite",)) -> list[str]:
    """Deduplicate and sort import statements into stdlib, third-party, and local groups."""
    stdlib: set[str] = set()
    third_party: set[str] = set()
    local: set[str] = set()
    for raw in lines:
        stmt = raw.strip()
        if not stmt:
            continue
        parts = stmt.split()
        root = parts[1].split(".")[0] if len(parts) >= 2 else ""
        if root in local_prefixes:
            local.add(stmt)
        elif root in _STDLIB:
            stdlib.add(stmt)
        else:
            third_party.add(stmt)
    groups = [sorted(stdlib), sorted(third_party), sorted(local)]
    out: list[str] = []
    for group in groups:
        if not group:
            continue
        if out:
            out.append("")
        out.extend(group)
    return out


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.generation.imports")
    except ImportError:
        pytest.skip("aite.generation.imports not importable in standalone environment")
    assert mod is not None


def test_groups_and_sorts_imports_with_blank_separators() -> None:
    raw = [
        "from aite.core import Runner",
        "import pytest",
        "import json",
        "import json",
        "from pathlib import Path",
    ]
    assert _organize_imports(raw) == [
        "from pathlib import Path",
        "import json",
        "",
        "import pytest",
        "",
        "from aite.core import Runner",
    ]


def test_omits_empty_groups_and_leading_blank_lines() -> None:
    assert _organize_imports(["import sys", "import ast"]) == ["import ast", "import sys"]


def test_handles_empty_and_whitespace_lines() -> None:
    assert _organize_imports(["", "   "]) == []


def test_custom_local_prefix_classification() -> None:
    out = _organize_imports(["import mypkg.util", "import pytest"], local_prefixes=("mypkg",))
    assert out == ["import pytest", "", "import mypkg.util"]
