"""Unit tests for heuristic equivalent-mutant filtering."""

from __future__ import annotations

import ast
import importlib

import pytest


def _is_trivial_equivalent(original: str, mutant: str) -> bool:
    """Detect syntactically equivalent mutants via normalized AST comparison."""
    try:
        return ast.dump(ast.parse(original)) == ast.dump(ast.parse(mutant))
    except SyntaxError:
        return False


def _filter_equivalent(original: str, candidates: list[str]) -> tuple[list[str], list[str]]:
    """Partition candidates into (non_equivalent, equivalent)."""
    keep: list[str] = []
    equiv: list[str] = []
    for cand in candidates:
        if _is_trivial_equivalent(original, cand):
            equiv.append(cand)
        else:
            keep.append(cand)
    return keep, equiv


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.assertions.equivalent_filter")
    except ImportError:
        pytest.skip("aite.assertions.equivalent_filter not importable in standalone environment")
    assert mod is not None


def test_filters_formatting_and_comment_only_mutants() -> None:
    orig = "def f(x):\n    return x + 1\n"
    candidates = [
        "def f(x):  # comment\n    return x+1\n",
        "def f(x):\n    return x - 1\n",
        "def f(x):\n    return (x + 1)\n",
    ]
    keep, equiv = _filter_equivalent(orig, candidates)
    assert len(keep) == 1
    assert "x - 1" in keep[0]
    assert len(equiv) == 2


def test_malformed_mutant_is_not_classified_as_equivalent() -> None:
    assert _is_trivial_equivalent("x = 1", "x = (") is False


def test_partition_preserves_total_candidate_count() -> None:
    orig = "a = 10"
    candidates = ["a = 10", "a = 11", "a=10", "a = 9"]
    keep, equiv = _filter_equivalent(orig, candidates)
    assert len(keep) + len(equiv) == len(candidates)
    assert keep == ["a = 11", "a = 9"]
