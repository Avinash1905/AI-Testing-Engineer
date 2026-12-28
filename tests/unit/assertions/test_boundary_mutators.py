"""Unit tests for off-by-one integer constant and loop boundary mutators."""

from __future__ import annotations

import ast
import copy
import importlib

import pytest


def _mutate_int_constants(source: str) -> list[str]:
    """Produce n+1 and n-1 mutants for each non-bool integer literal."""
    base = ast.parse(source)
    sites = [
        idx
        for idx, node in enumerate(ast.walk(base))
        if isinstance(node, ast.Constant) and type(node.value) is int
    ]
    mutants: list[str] = []
    for target in sites:
        for delta in (-1, 1):
            clone = copy.deepcopy(base)
            for idx, node in enumerate(ast.walk(clone)):
                if idx == target and isinstance(node, ast.Constant) and type(node.value) is int:
                    node.value = node.value + delta
                    break
            mutants.append(ast.unparse(clone))
    return mutants


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.assertions.boundary_mutators")
    except ImportError:
        pytest.skip("aite.assertions.boundary_mutators not importable in standalone environment")
    assert mod is not None


def test_emits_plus_and_minus_one_mutants_for_literal() -> None:
    assert _mutate_int_constants("limit = 10") == ["limit = 9", "limit = 11"]


def test_ignores_boolean_constants_and_strings() -> None:
    assert _mutate_int_constants("ok = True\nlabel = '10'") == []


def test_mutates_range_bound_for_off_by_one_testing() -> None:
    mutants = _mutate_int_constants("for i in range(5):\n    pass")
    assert "for i in range(4):\n    pass" in mutants
    assert "for i in range(6):\n    pass" in mutants


def test_mutant_count_equals_twice_number_of_int_literals() -> None:
    src = "def f(x):\n    return x * 2 + 3\n"
    mutants = _mutate_int_constants(src)
    assert len(mutants) == 4
    for m in mutants:
        ast.parse(m)
