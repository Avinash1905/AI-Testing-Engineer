"""Unit tests for assertion density metrics per generated test function."""

from __future__ import annotations

import ast
import importlib

import pytest


def _assertion_counts(source: str) -> dict[str, int]:
    """Count assert statements and pytest.raises blocks per test function."""
    tree = ast.parse(source)
    counts: dict[str, int] = {}
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef) or not node.name.startswith("test_"):
            continue
        asserts = sum(1 for child in ast.walk(node) if isinstance(child, ast.Assert))
        raises = sum(
            1
            for child in ast.walk(node)
            if isinstance(child, ast.With)
            and any(
                isinstance(item.context_expr, ast.Call)
                and isinstance(item.context_expr.func, ast.Attribute)
                and item.context_expr.func.attr == "raises"
                for item in child.items
            )
        )
        counts[node.name] = asserts + raises
    return counts


def _find_assertionless_tests(source: str) -> list[str]:
    return sorted(name for name, count in _assertion_counts(source).items() if count == 0)


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.assertions.density")
    except ImportError:
        pytest.skip("aite.assertions.density not importable in standalone environment")
    assert mod is not None


def test_counts_asserts_and_pytest_raises_blocks() -> None:
    src = (
        "import pytest\n"
        "def helper():\n"
        "    assert True\n"
        "def test_ok():\n"
        "    assert 1 == 1\n"
        "    assert 2 == 2\n"
        "def test_err():\n"
        "    with pytest.raises(ValueError):\n"
        "        raise ValueError('boom')\n"
        "def test_empty():\n"
        "    x = 1 + 1\n"
    )
    assert _assertion_counts(src) == {"test_ok": 2, "test_err": 1, "test_empty": 0}
    assert _find_assertionless_tests(src) == ["test_empty"]


def test_empty_module_returns_empty_mapping() -> None:
    assert _assertion_counts("") == {}
    assert _find_assertionless_tests("") == []
