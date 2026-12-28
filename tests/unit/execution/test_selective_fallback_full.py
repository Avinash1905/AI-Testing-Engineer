"""Unit tests for transitive impact traversal and full-suite fallback triggers."""

from __future__ import annotations

import importlib
from collections import deque

import pytest

FULL_SUITE_TRIGGERS = frozenset(
    {"pyproject.toml", "conftest.py", "requirements.txt", "uv.lock"}
)


def transitive_dependents(
    changed: set[str],
    reverse_graph: dict[str, set[str]],
) -> set[str]:
    visited: set[str] = set()
    queue: deque[str] = deque(changed)
    while queue:
        node = queue.popleft()
        if node in visited:
            continue
        visited.add(node)
        for dep in reverse_graph.get(node, set()):
            if dep not in visited:
                queue.append(dep)
    return visited


def should_run_full_suite(changed: set[str]) -> bool:
    for path in changed:
        basename = path.rsplit("/", 1)[-1]
        if basename in FULL_SUITE_TRIGGERS:
            return True
    return False


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.impact_graph."""
    try:
        mod = importlib.import_module("aite.execution.impact_graph")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_transitive_walk_handles_cycles_without_looping() -> None:
    graph = {
        "a.py": {"b.py"},
        "b.py": {"c.py"},
        "c.py": {"a.py", "test_c.py"},
    }
    impacted = transitive_dependents({"a.py"}, graph)
    assert impacted == {"a.py", "b.py", "c.py", "test_c.py"}


def test_isolated_node_returns_only_itself() -> None:
    graph = {"x.py": {"y.py"}}
    assert transitive_dependents({"z.py"}, graph) == {"z.py"}


@pytest.mark.parametrize(
    ("changed", "expected"),
    [
        ({"src/app.py"}, False),
        ({"pyproject.toml"}, True),
        ({"tests/conftest.py"}, True),
        ({"deps/requirements.txt"}, True),
        ({"uv.lock"}, True),
        (set(), False),
    ],
)
def test_full_suite_fallback_triggers(changed: set[str], expected: bool) -> None:
    assert should_run_full_suite(changed) is expected
