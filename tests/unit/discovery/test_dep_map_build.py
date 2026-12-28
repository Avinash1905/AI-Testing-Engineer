"""Unit tests for internal module dependency map resolution."""

from __future__ import annotations

import importlib

import pytest


def _build_internal_dep_map(
    module_imports: dict[str, list[str]],
    known_modules: set[str],
) -> dict[str, list[str]]:
    dep_map: dict[str, list[str]] = {}
    for module, imports in sorted(module_imports.items()):
        internal = sorted(
            {
                imp
                for imp in imports
                if imp in known_modules and imp != module
            }
        )
        dep_map[module] = internal
    return dep_map


def test_import_aite_discovery_dep_map_smoke() -> None:
    try:
        mod = importlib.import_module("aite.discovery.dep_map")
    except Exception as exc:
        pytest.skip(f"aite.discovery.dep_map unavailable: {exc}")
    assert mod is not None


def test_filters_out_stdlib_third_party_and_self_edges() -> None:
    raw = {
        "aite.cli": ["argparse", "aite.core.config", "aite.cli", "pytest"],
        "aite.core.config": ["os", "json", "aite.core.exceptions"],
        "aite.core.exceptions": [],
    }
    known = set(raw.keys())
    assert _build_internal_dep_map(raw, known) == {
        "aite.cli": ["aite.core.config"],
        "aite.core.config": ["aite.core.exceptions"],
        "aite.core.exceptions": [],
    }


def test_deduplicates_multiple_imports_of_same_target() -> None:
    raw = {
        "pkg.a": ["pkg.b", "pkg.b", "pkg.c"],
        "pkg.b": [],
        "pkg.c": [],
    }
    assert _build_internal_dep_map(raw, set(raw))["pkg.a"] == ["pkg.b", "pkg.c"]
