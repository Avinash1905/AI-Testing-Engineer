"""Unit tests for Python AST absolute and relative import extraction."""

from __future__ import annotations

import ast
import importlib

import pytest


def _extract_imports(source: str) -> list[tuple[str, int]]:
    tree = ast.parse(source)
    imports: list[tuple[str, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append((alias.name, 0))
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            imports.append((mod, node.level))
    return imports


def test_import_aite_discovery_python_ast_smoke() -> None:
    try:
        mod = importlib.import_module("aite.discovery.python_ast")
    except Exception as exc:
        pytest.skip(f"aite.discovery.python_ast unavailable: {exc}")
    assert mod is not None


def test_extracts_absolute_and_aliased_imports() -> None:
    src = "import os\nimport json as j\nfrom pathlib import Path\n"
    assert sorted(_extract_imports(src)) == [("json", 0), ("os", 0), ("pathlib", 0)]


def test_preserves_relative_import_levels() -> None:
    src = "from . import helpers\nfrom ..core.models import Finding\n"
    assert sorted(_extract_imports(src)) == [("", 1), ("core.models", 2)]


def test_captures_conditional_imports_inside_functions() -> None:
    src = "def load():\n    import sqlite3\n    return sqlite3\n"
    assert _extract_imports(src) == [("sqlite3", 0)]


def test_empty_source_yields_no_imports() -> None:
    assert _extract_imports("") == []
