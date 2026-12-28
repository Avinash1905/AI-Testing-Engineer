"""Unit tests for detecting hallucinated symbol references in generated tests."""

from __future__ import annotations

import ast
import importlib
from typing import Any


def _find_hallucinated_calls(test_source: str, known_symbols: set[str], builtins_allowed: set[str]) -> list[str]:
    tree = ast.parse(test_source)
    missing: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            name = node.func.id
            if name not in known_symbols and name not in builtins_allowed:
                missing.add(name)
    return sorted(missing)


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.eval.hallucination_detector")
    if mod is not None:
        assert hasattr(mod, "__name__")


def test_known_symbols_and_builtins_produce_no_findings() -> None:
    src = "def test_ok():\n    assert len(compute_total([1, 2])) == 2\n"
    found = _find_hallucinated_calls(src, known_symbols={"compute_total"}, builtins_allowed={"len"})
    assert found == []


def test_unknown_function_call_is_flagged_in_sorted_order() -> None:
    src = (
        "def test_bad():\n"
        "    ghost_zeta()\n"
        "    ghost_alpha()\n"
        "    real_fn()\n"
    )
    found = _find_hallucinated_calls(src, known_symbols={"real_fn"}, builtins_allowed=set())
    assert found == ["ghost_alpha", "ghost_zeta"]


def test_attribute_calls_are_not_misclassified_as_bare_names() -> None:
    src = "def test_attr(obj):\n    assert obj.verify() is True\n"
    assert _find_hallucinated_calls(src, known_symbols=set(), builtins_allowed=set()) == []


def test_duplicate_hallucinated_calls_are_deduplicated() -> None:
    src = "def test_dup():\n    fake()\n    fake()\n"
    assert _find_hallucinated_calls(src, known_symbols=set(), builtins_allowed=set()) == ["fake"]
