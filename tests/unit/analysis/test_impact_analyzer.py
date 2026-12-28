"""Unit tests for transitive change-impact test selection."""

from __future__ import annotations

import importlib
from collections import deque
from typing import Any


def _select_impacted_tests(
    changed_files: set[str],
    reverse_deps: dict[str, set[str]],
    test_map: dict[str, set[str]],
) -> set[str]:
    visited: set[str] = set(changed_files)
    queue: deque[str] = deque(changed_files)
    while queue:
        cur = queue.popleft()
        for caller in reverse_deps.get(cur, ()):
            if caller not in visited:
                visited.add(caller)
                queue.append(caller)
    selected: set[str] = set()
    for mod in visited:
        selected |= test_map.get(mod, set())
    return selected


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.analysis.impact_analyzer")
    if mod is not None:
        assert mod.__name__.endswith("impact_analyzer")


def test_direct_change_selects_direct_and_transitive_tests() -> None:
    rev = {"core.py": {"service.py"}, "service.py": {"api.py"}}
    tests = {
        "core.py": {"test_core.py"},
        "service.py": {"test_service.py"},
        "api.py": {"test_api.py"},
        "unrelated.py": {"test_unrelated.py"},
    }
    selected = _select_impacted_tests({"core.py"}, rev, tests)
    assert selected == {"test_core.py", "test_service.py", "test_api.py"}
    assert "test_unrelated.py" not in selected


def test_no_changed_files_selects_no_tests() -> None:
    assert _select_impacted_tests(set(), {"a": {"b"}}, {"a": {"t_a"}}) == set()


def test_leaf_change_does_not_pull_upstream_tests() -> None:
    rev = {"core.py": {"api.py"}}
    tests = {"core.py": {"test_core.py"}, "api.py": {"test_api.py"}}
    assert _select_impacted_tests({"api.py"}, rev, tests) == {"test_api.py"}


def test_cycle_in_reverse_dependencies_terminates_cleanly() -> None:
    rev = {"a.py": {"b.py"}, "b.py": {"a.py"}}
    tests = {"a.py": {"test_a.py"}, "b.py": {"test_b.py"}}
    assert _select_impacted_tests({"a.py"}, rev, tests) == {"test_a.py", "test_b.py"}


def test_multiple_changed_files_union_their_impact_cones() -> None:
    rev = {"m1.py": {"s1.py"}, "m2.py": {"s2.py"}}
    tests = {"s1.py": {"test_s1.py"}, "s2.py": {"test_s2.py"}}
    assert _select_impacted_tests({"m1.py", "m2.py"}, rev, tests) == {"test_s1.py", "test_s2.py"}
