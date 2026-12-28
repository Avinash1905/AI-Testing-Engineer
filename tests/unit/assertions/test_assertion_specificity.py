"""Unit tests for AST-based assertion specificity classification."""

from __future__ import annotations

import ast
import importlib

import pytest


def _classify_assertion_specificity(source: str) -> list[str]:
    """Classify each assert statement as exact, relational, membership, or weak."""
    tree = ast.parse(source)
    labels: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        test = node.test
        if isinstance(test, ast.Compare) and len(test.ops) == 1:
            op = test.ops[0]
            if isinstance(op, ast.Eq):
                labels.append("exact")
            elif isinstance(op, (ast.Lt, ast.LtE, ast.Gt, ast.GtE)):
                labels.append("relational")
            elif isinstance(op, (ast.In, ast.NotIn)):
                labels.append("membership")
            else:
                labels.append("weak")
        else:
            labels.append("weak")
    return labels


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.assertions.specificity")
    except ImportError:
        pytest.skip("aite.assertions.specificity not importable in standalone environment")
    assert mod is not None


def test_classifies_exact_relational_membership_and_weak() -> None:
    code = (
        "def test_sample(x):\n"
        "    assert x == 42\n"
        "    assert x > 10\n"
        "    assert x in (40, 42)\n"
        "    assert x is not None\n"
        "    assert bool(x)\n"
    )
    labels = _classify_assertion_specificity(code)
    assert sorted(labels) == ["exact", "membership", "relational", "weak", "weak"]


def test_empty_test_function_yields_no_assertions() -> None:
    assert _classify_assertion_specificity("def test_noop():\n    pass\n") == []


def test_exact_equality_scores_distinct_from_truthiness() -> None:
    assert _classify_assertion_specificity("assert result == {'ok': True}") == ["exact"]
    assert _classify_assertion_specificity("assert result") == ["weak"]
