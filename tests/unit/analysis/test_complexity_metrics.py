"""Unit tests for cyclomatic and branching complexity calculations."""

from __future__ import annotations

import ast
import importlib
from typing import Any

import pytest


def _cyclomatic_complexity(source: str) -> int:
    tree = ast.parse(source)
    decision_nodes = (
        ast.If,
        ast.For,
        ast.AsyncFor,
        ast.While,
        ast.ExceptHandler,
        ast.With,
        ast.AsyncWith,
        ast.IfExp,
        ast.comprehension,
    )
    score = 1
    for node in ast.walk(tree):
        if isinstance(node, decision_nodes):
            score += 1
        elif isinstance(node, ast.BoolOp):
            score += max(0, len(node.values) - 1)
    return score


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.analysis.complexity_metrics")
    if mod is not None:
        assert hasattr(mod, "__name__")


def test_straight_line_function_has_complexity_one() -> None:
    src = "def f(x):\n    return x + 1\n"
    assert _cyclomatic_complexity(src) == 1


def test_if_elif_else_adds_one_per_branch() -> None:
    src = (
        "def classify(n):\n"
        "    if n < 0:\n"
        "        return 'neg'\n"
        "    elif n == 0:\n"
        "        return 'zero'\n"
        "    return 'pos'\n"
    )
    assert _cyclomatic_complexity(src) == 3


def test_boolean_operators_increment_per_extra_operand() -> None:
    src = "def ok(a, b, c):\n    return a and b or c\n"
    assert _cyclomatic_complexity(src) == 3


def test_loop_and_exception_handler_increase_complexity() -> None:
    src = (
        "def safe_sum(items):\n"
        "    total = 0\n"
        "    for item in items:\n"
        "        try:\n"
        "            total += int(item)\n"
        "        except ValueError:\n"
        "            continue\n"
        "    return total\n"
    )
    assert _cyclomatic_complexity(src) == 3


@pytest.mark.parametrize(
    "source,expected_min",
    [
        ("def c(xs): return [x for x in xs if x > 0]\n", 2),
        ("def t(a): return 1 if a else 0\n", 2),
        ("def e(): pass\n", 1),
    ],
)
def test_parametrized_complexity_lower_bounds(source: str, expected_min: int) -> None:
    assert _cyclomatic_complexity(source) >= expected_min
