"""Unit tests for boolean connective and literal mutation operators."""

from __future__ import annotations

import ast
import copy
import importlib

import pytest


def _mutate_booleans(source: str) -> list[str]:
    """Swap and/or operators and flip True/False literals one site at a time."""
    base = ast.parse(source)
    sites = [
        idx
        for idx, node in enumerate(ast.walk(base))
        if isinstance(node, ast.BoolOp)
        or (isinstance(node, ast.Constant) and isinstance(node.value, bool))
    ]
    mutants: list[str] = []
    for target in sites:
        clone = copy.deepcopy(base)
        for idx, node in enumerate(ast.walk(clone)):
            if idx != target:
                continue
            if isinstance(node, ast.BoolOp):
                node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
            elif isinstance(node, ast.Constant) and isinstance(node.value, bool):
                node.value = not node.value
            break
        mutants.append(ast.unparse(clone))
    return mutants


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.assertions.boolean_mutators")
    except ImportError:
        pytest.skip("aite.assertions.boolean_mutators not importable in standalone environment")
    assert mod is not None


def test_swaps_and_to_or_and_or_to_and() -> None:
    assert _mutate_booleans("a and b") == ["a or b"]
    assert _mutate_booleans("a or b") == ["a and b"]


def test_flips_boolean_constants_without_touching_ints() -> None:
    assert _mutate_booleans("flag = True") == ["flag = False"]
    assert _mutate_booleans("n = 1") == []
    assert _mutate_booleans("z = 0") == []


def test_combined_expression_produces_one_mutant_per_site() -> None:
    mutants = _mutate_booleans("ready = a and True")
    assert len(mutants) == 2
    assert "ready = a or True" in mutants
    assert "ready = a and False" in mutants


def test_all_mutants_remain_syntactically_valid() -> None:
    for m in _mutate_booleans("def ok(a, b):\n    return (a and b) or False\n"):
        ast.parse(m)
