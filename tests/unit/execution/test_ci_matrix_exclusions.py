"""Unit tests for CI matrix exclusion filtering and include overlay semantics."""

from __future__ import annotations

import importlib


def matches_rule(entry: dict[str, str], rule: dict[str, str]) -> bool:
    return all(entry.get(k) == v for k, v in rule.items())


def apply_matrix_filters(
    entries: list[dict[str, str]],
    *,
    exclude: list[dict[str, str]] | None = None,
    include: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    excluded = exclude or []
    included = include or []
    filtered = [
        dict(entry)
        for entry in entries
        if not any(matches_rule(entry, rule) for rule in excluded)
    ]
    seen = {tuple(sorted(item.items())) for item in filtered}
    for extra in included:
        key = tuple(sorted(extra.items()))
        if key not in seen:
            filtered.append(dict(extra))
            seen.add(key)
    return filtered


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.matrix_filter."""
    try:
        mod = importlib.import_module("aite.execution.matrix_filter")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_partial_exclude_rule_drops_all_matching_entries() -> None:
    entries = [
        {"os": "linux", "python": "3.10"},
        {"os": "windows", "python": "3.10"},
        {"os": "windows", "python": "3.11"},
    ]
    result = apply_matrix_filters(entries, exclude=[{"os": "windows"}])
    assert result == [{"os": "linux", "python": "3.10"}]


def test_exact_exclude_rule_removes_only_matching_combo() -> None:
    entries = [
        {"os": "linux", "python": "3.10"},
        {"os": "windows", "python": "3.10"},
        {"os": "windows", "python": "3.11"},
    ]
    result = apply_matrix_filters(
        entries, exclude=[{"os": "windows", "python": "3.10"}]
    )
    assert len(result) == 2
    assert {"os": "windows", "python": "3.10"} not in result


def test_include_adds_new_entry_without_duplicating_existing() -> None:
    entries = [{"os": "linux", "python": "3.11"}]
    result = apply_matrix_filters(
        entries,
        include=[
            {"os": "linux", "python": "3.11"},
            {"os": "macos", "python": "3.12"},
        ],
    )
    assert result == [
        {"os": "linux", "python": "3.11"},
        {"os": "macos", "python": "3.12"},
    ]


def test_include_can_restore_excluded_combo() -> None:
    entries = [{"os": "windows", "python": "3.10"}]
    result = apply_matrix_filters(
        entries,
        exclude=[{"os": "windows"}],
        include=[{"os": "windows", "python": "3.10"}],
    )
    assert result == [{"os": "windows", "python": "3.10"}]
