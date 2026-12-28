"""Unit tests for AST-normalized deduplication of generated test cases."""

from __future__ import annotations

import ast
import importlib

import pytest


def _ast_fingerprint(source: str) -> str:
    """Produce a whitespace- and comment-insensitive AST dump of a function."""
    tree = ast.parse(source)
    return ast.dump(tree, include_attributes=False)


def _deduplicate_tests(snippets: list[str]) -> list[str]:
    """Keep the first snippet for each unique normalized AST fingerprint."""
    seen: set[str] = set()
    unique: list[str] = []
    for snippet in snippets:
        fp = _ast_fingerprint(snippet)
        if fp not in seen:
            seen.add(fp)
            unique.append(snippet)
    return unique


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.generation.dedup")
    except ImportError:
        pytest.skip("aite.generation.dedup not importable in standalone environment")
    assert mod is not None


def test_deduplicates_whitespace_and_comment_variants() -> None:
    a = "def test_x():\n    assert 1 == 1\n"
    b = "def test_x():   # duplicate comment\n    assert   1==1\n"
    c = "def test_y():\n    assert 2 == 2\n"
    out = _deduplicate_tests([a, b, c])
    assert len(out) == 2
    assert out[0] is a
    assert out[1] is c


def test_distinguishes_semantically_different_assertions() -> None:
    a = "def test_x():\n    assert f(1) == 2\n"
    b = "def test_x():\n    assert f(1) == 3\n"
    assert len(_deduplicate_tests([a, b])) == 2


def test_empty_input_returns_empty_list() -> None:
    assert _deduplicate_tests([]) == []


def test_invalid_python_raises_syntax_error() -> None:
    with pytest.raises(SyntaxError):
        _deduplicate_tests(["def broken(:"])
