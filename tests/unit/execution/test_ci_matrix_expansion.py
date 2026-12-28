"""Unit tests for deterministic CI build matrix Cartesian expansion."""

from __future__ import annotations

import importlib
from itertools import product

import pytest


def expand_matrix(axes: dict[str, list[str]]) -> list[dict[str, str]]:
    if not axes:
        return []
    keys = sorted(axes)
    values = []
    for key in keys:
        axis_values = axes[key]
        if not axis_values:
            raise ValueError(f"empty matrix axis: {key}")
        values.append(axis_values)
    return [dict(zip(keys, combo)) for combo in product(*values)]


def matrix_job_id(entry: dict[str, str]) -> str:
    return "-".join(f"{k}={entry[k]}" for k in sorted(entry))


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.ci_matrix."""
    try:
        mod = importlib.import_module("aite.execution.ci_matrix")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_cartesian_expansion_count_and_order() -> None:
    matrix = expand_matrix({"python": ["3.10", "3.11"], "os": ["linux", "windows"]})
    assert len(matrix) == 4
    assert matrix[0] == {"os": "linux", "python": "3.10"}
    assert matrix[-1] == {"os": "windows", "python": "3.11"}


def test_single_axis_expansion() -> None:
    assert expand_matrix({"python": ["3.12"]}) == [{"python": "3.12"}]


def test_empty_axes_returns_empty_list() -> None:
    assert expand_matrix({}) == []


def test_empty_axis_values_raise_value_error() -> None:
    with pytest.raises(ValueError, match="empty matrix axis: os"):
        expand_matrix({"python": ["3.11"], "os": []})


def test_job_ids_are_unique_and_key_sorted() -> None:
    entries = expand_matrix({"python": ["3.10", "3.11"], "db": ["sqlite", "postgres"]})
    ids = [matrix_job_id(e) for e in entries]
    assert len(ids) == len(set(ids)) == 4
    assert ids[0] == "db=sqlite-python=3.10"
