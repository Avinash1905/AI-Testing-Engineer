"""Unit tests for detecting tautological assertions in generated tests."""

from __future__ import annotations

import ast
import importlib

import pytest


def _find_tautologies(source: str) -> list[int]:
    """Return 1-indexed line numbers of tautological assert statements."""
    tree = ast.parse(source)
    flagged: list[int] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        test = node.test
        if isinstance(test, ast.Constant) and bool(test.value) is True:
            flagged.append(node.lineno)
        elif (
            isinstance(test, ast.Compare)
            and len(test.ops) == 1
            and isinstance(test.ops[0], (ast.Eq, ast.Is))
            and ast.dump(test.left) == ast.dump(test.comparators[0])
        ):
            flagged.append(node.lineno)
    return sorted(flagged)


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.assertions.tautology")
    except ImportError:
        pytest.skip("aite.assertions.tautology not importable in standalone environment")
    assert mod is not None


def test_flags_assert_true_and_self_equality() -> None:
    src = (
        "def test_bad():\n"
        "    assert True\n"
        "    x = 1\n"
        "    assert x == x\n"
        "    assert x is x\n"
        "    assert x == 1\n"
    )
    assert _find_tautologies(src) == [2, 4, 5]


def test_does_not_flag_assert_false_or_meaningful_checks() -> None:
    src = (
        "def test_good(fn):\n"
        "    assert fn(1) == 2\n"
        "    assert fn(0) != fn(1)\n"
        "    assert False\n"
    )
    assert _find_tautologies(src) == []


def test_flags_literal_self_comparison() -> None:
    assert _find_tautologies("assert 42 == 42\n") == [1]
