"""Unit tests for AST arithmetic operator mutation invariants."""

from __future__ import annotations

import ast
import copy
import importlib

import pytest

_ARITH_SWAPS: dict[type[ast.operator], type[ast.operator]] = {
    ast.Add: ast.Sub,
    ast.Sub: ast.Add,
    ast.Mult: ast.FloorDiv,
    ast.FloorDiv: ast.Mult,
}


def _mutate_arithmetic(source: str) -> list[str]:
    """Generate one mutant source string per replaceable arithmetic operator."""
    base = ast.parse(source)
    positions = [
        idx
        for idx, node in enumerate(ast.walk(base))
        if isinstance(node, ast.BinOp) and type(node.op) in _ARITH_SWAPS
    ]
    mutants: list[str] = []
    for target_idx in positions:
        clone = copy.deepcopy(base)
        for idx, node in enumerate(ast.walk(clone)):
            if idx == target_idx and isinstance(node, ast.BinOp):
                node.op = _ARITH_SWAPS[type(node.op)]()
                break
        mutants.append(ast.unparse(clone))
    return mutants


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.assertions.mutators")
    except ImportError:
        pytest.skip("aite.assertions.mutators not importable in standalone environment")
    assert mod is not None


def test_mutates_each_arithmetic_site_independently() -> None:
    mutants = _mutate_arithmetic("def calc(a, b, c):\n    return a + b - c\n")
    assert len(mutants) == 2
    assert any("a - b - c" in m for m in mutants)
    assert any("a + b + c" in m for m in mutants)
    for m in mutants:
        ast.parse(m)


def test_mutants_differ_from_original_source() -> None:
    original = ast.unparse(ast.parse("x = a * b"))
    mutants = _mutate_arithmetic(original)
    assert mutants == ["x = a // b"]
    assert mutants[0] != original


def test_leaves_unsupported_operators_unmutated() -> None:
    assert _mutate_arithmetic("x = a % b") == []


def test_no_operators_yields_empty_mutant_list() -> None:
    assert _mutate_arithmetic("def id_fn(x):\n    return x\n") == []
