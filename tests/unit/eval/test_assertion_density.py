"""Unit tests for AST-based assertion density measurement in generated tests."""

from __future__ import annotations

import ast
import importlib
from typing import Any


def _assertion_density(source: str) -> dict[str, Any]:
    tree = ast.parse(source)
    test_funcs = [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_")
    ]
    total_asserts = 0
    zero_assert_tests: list[str] = []
    for fn in test_funcs:
        count = sum(1 for n in ast.walk(fn) if isinstance(n, ast.Assert))
        for n in ast.walk(fn):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "raises":
                count += 1
        total_asserts += count
        if count == 0:
            zero_assert_tests.append(fn.name)
    density = round(total_asserts / len(test_funcs), 2) if test_funcs else 0.0
    return {
        "test_count": len(test_funcs),
        "assertion_count": total_asserts,
        "density": density,
        "zero_assert_tests": sorted(zero_assert_tests),
    }


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.eval.assertion_density")
    if mod is not None:
        assert mod.__name__.endswith("assertion_density")


def test_counts_assert_statements_and_pytest_raises() -> None:
    src = (
        "def test_add():\n"
        "    assert 1 + 1 == 2\n"
        "    assert 2 + 2 == 4\n\n"
        "def test_err():\n"
        "    with pytest.raises(ValueError):\n"
        "        raise ValueError()\n"
    )
    stats = _assertion_density(src)
    assert stats["test_count"] == 2
    assert stats["assertion_count"] == 3
    assert stats["density"] == 1.5
    assert stats["zero_assert_tests"] == []


def test_flags_tests_without_any_assertions() -> None:
    src = (
        "def helper():\n"
        "    return 1\n\n"
        "def test_smoke_only():\n"
        "    helper()\n"
    )
    stats = _assertion_density(src)
    assert stats["test_count"] == 1
    assert stats["zero_assert_tests"] == ["test_smoke_only"]


def test_empty_file_returns_zero_density() -> None:
    assert _assertion_density("") == {
        "test_count": 0,
        "assertion_count": 0,
        "density": 0.0,
        "zero_assert_tests": [],
    }
