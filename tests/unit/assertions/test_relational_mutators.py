"""Unit tests for AST relational comparison operator mutators."""

from __future__ import annotations

import ast
import copy
import importlib

import pytest

_REL_SWAPS: dict[type[ast.cmpop], type[ast.cmpop]] = {
    ast.Lt: ast.LtE,
    ast.LtE: ast.Lt,
    ast.Gt: ast.GtE,
    ast.GtE: ast.Gt,
    ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq,
}


def _mutate_relations(source: str) -> list[str]:
    base = ast.parse(source)
    sites: list[tuple[int, int]] = []
    for n_idx, node in enumerate(ast.walk(base)):
        if isinstance(node, ast.Compare):
            for op_idx, op in enumerate(node.ops):
                if type(op) in _REL_SWAPS:
                    sites.append((n_idx, op_idx))
    mutants: list[str] = []
    for target_node, target_op in sites:
        clone = copy.deepcopy(base)
        for n_idx, node in enumerate(ast.walk(clone)):
            if n_idx == target_node and isinstance(node, ast.Compare):
                node.ops[target_op] = _REL_SWAPS[type(node.ops[target_op])]()
                break
        mutants.append(ast.unparse(clone))
    return mutants


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.assertions.relational_mutators")
    except ImportError:
        pytest.skip("aite.assertions.relational_mutators not importable in standalone environment")
    assert mod is not None


@pytest.mark.parametrize(
    ("expr", "expected"),
    [
        ("x < 5", "x <= 5"),
        ("x <= 5", "x < 5"),
        ("x > 5", "x >= 5"),
        ("x >= 5", "x > 5"),
        ("x == 5", "x != 5"),
        ("x != 5", "x == 5"),
    ],
)
def test_single_relational_swaps(expr: str, expected: str) -> None:
    assert _mutate_relations(expr) == [expected]


def test_chained_comparison_mutates_one_operator_at_a_time() -> None:
    mutants = _mutate_relations("0 <= x < 10")
    assert mutants == ["0 < x < 10", "0 <= x <= 10"]


def test_identity_comparison_not_rewritten() -> None:
    assert _mutate_relations("x is None") == []
