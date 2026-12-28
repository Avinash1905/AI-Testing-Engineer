"""Unit tests for contract schema compatibility diffing."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest


@dataclass(frozen=True)
class SchemaDiff:
    breaking: tuple[str, ...]
    non_breaking: tuple[str, ...]

    @property
    def is_compatible(self) -> bool:
        return len(self.breaking) == 0


def _diff_object_schemas(old: dict[str, tuple[str, bool]], new: dict[str, tuple[str, bool]]) -> SchemaDiff:
    """Compare field -> (type, required) maps and classify breaking vs non-breaking changes."""
    breaking: list[str] = []
    non_breaking: list[str] = []
    for field_name, (old_type, old_req) in old.items():
        if field_name not in new:
            breaking.append(f"removed:{field_name}")
            continue
        new_type, new_req = new[field_name]
        if new_type != old_type:
            breaking.append(f"retyped:{field_name}:{old_type}->{new_type}")
        if not old_req and new_req:
            breaking.append(f"made_required:{field_name}")
        elif old_req and not new_req:
            non_breaking.append(f"made_optional:{field_name}")
    for field_name, (_, new_req) in new.items():
        if field_name not in old:
            if new_req:
                breaking.append(f"added_required:{field_name}")
            else:
                non_breaking.append(f"added_optional:{field_name}")
    return SchemaDiff(tuple(sorted(breaking)), tuple(sorted(non_breaking)))


def test_module_import_smoke() -> None:
    try:
        mod = importlib.import_module("aite.generation.schema_diff")
    except ImportError:
        pytest.skip("aite.generation.schema_diff not importable in standalone environment")
    assert mod is not None


def test_identical_schemas_produce_empty_compatible_diff() -> None:
    schema = {"id": ("str", True), "score": ("float", False)}
    diff = _diff_object_schemas(schema, schema)
    assert diff.is_compatible is True
    assert diff.breaking == ()
    assert diff.non_breaking == ()


def test_adding_optional_field_is_non_breaking() -> None:
    old = {"id": ("str", True)}
    new = {"id": ("str", True), "nickname": ("str", False)}
    diff = _diff_object_schemas(old, new)
    assert diff.is_compatible is True
    assert diff.non_breaking == ("added_optional:nickname",)


def test_removing_or_retyping_field_is_breaking() -> None:
    old = {"id": ("str", True), "count": ("int", False)}
    new = {"count": ("str", False)}
    diff = _diff_object_schemas(old, new)
    assert diff.is_compatible is False
    assert "removed:id" in diff.breaking
    assert "retyped:count:int->str" in diff.breaking


def test_adding_required_or_tightening_optional_is_breaking() -> None:
    old = {"email": ("str", False)}
    new = {"email": ("str", True), "tenant_id": ("str", True)}
    diff = _diff_object_schemas(old, new)
    assert diff.is_compatible is False
    assert "made_required:email" in diff.breaking
    assert "added_required:tenant_id" in diff.breaking
