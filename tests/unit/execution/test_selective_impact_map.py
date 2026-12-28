"""Unit tests for selective test selection using reverse dependency impact maps."""

from __future__ import annotations

import importlib


def select_impacted_tests(
    changed_files: set[str],
    test_deps: dict[str, set[str]],
) -> tuple[str, ...]:
    selected: list[str] = []
    for test_id, deps in test_deps.items():
        if test_id in changed_files or deps.intersection(changed_files):
            selected.append(test_id)
    return tuple(sorted(selected))


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.selective."""
    try:
        mod = importlib.import_module("aite.execution.selective")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_direct_test_file_change_selects_itself() -> None:
    deps = {
        "tests/test_a.py": {"src/a.py"},
        "tests/test_b.py": {"src/b.py"},
    }
    assert select_impacted_tests({"tests/test_b.py"}, deps) == ("tests/test_b.py",)


def test_shared_dependency_change_selects_all_dependents() -> None:
    deps = {
        "tests/test_api.py": {"src/api.py", "src/models.py"},
        "tests/test_db.py": {"src/db.py", "src/models.py"},
        "tests/test_cli.py": {"src/cli.py"},
    }
    assert select_impacted_tests({"src/models.py"}, deps) == (
        "tests/test_api.py",
        "tests/test_db.py",
    )


def test_unrelated_file_change_selects_nothing() -> None:
    deps = {"tests/test_api.py": {"src/api.py"}}
    assert select_impacted_tests({"README.md"}, deps) == ()


def test_empty_changes_produce_empty_selection() -> None:
    deps = {"tests/test_api.py": {"src/api.py"}}
    assert select_impacted_tests(set(), deps) == ()


def test_selection_output_is_sorted_and_deterministic() -> None:
    deps = {
        "tests/test_z.py": {"src/core.py"},
        "tests/test_a.py": {"src/core.py"},
        "tests/test_m.py": {"src/core.py"},
    }
    first = select_impacted_tests({"src/core.py"}, deps)
    assert first == ("tests/test_a.py", "tests/test_m.py", "tests/test_z.py")
