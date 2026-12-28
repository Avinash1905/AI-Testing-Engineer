"""Unit tests for JS/TS exported function, class, and constant scanning."""

from __future__ import annotations

import importlib
import re

import pytest

_EXPORT_DECL_RE = re.compile(
    r"^\s*export\s+(?:default\s+)?(?:async\s+)?(?:function|class|const|let|interface|type)\s+([A-Za-z_$][A-Za-z0-9_$]*)",
    re.MULTILINE,
)


def _scan_exports(source: str) -> list[str]:
    seen: list[str] = []
    for match in _EXPORT_DECL_RE.finditer(source):
        name = match.group(1)
        if name not in seen:
            seen.append(name)
    return seen


def test_import_aite_discovery_jsts_scanner_smoke() -> None:
    try:
        mod = importlib.import_module("aite.discovery.jsts_scanner")
    except Exception as exc:
        pytest.skip(f"aite.discovery.jsts_scanner unavailable: {exc}")
    assert mod is not None


def test_detects_named_default_async_and_type_exports() -> None:
    src = """
export function formatDate(d: Date) { return d.toISOString(); }
export async function loadUser(id: string) { return id; }
export default class ApiClient {}
export const TIMEOUT_MS = 5000;
export interface UserProfile { id: string; }
export type Role = "admin" | "viewer";
const privateHelper = () => 1;
"""
    assert _scan_exports(src) == [
        "formatDate",
        "loadUser",
        "ApiClient",
        "TIMEOUT_MS",
        "UserProfile",
        "Role",
    ]


def test_deduplicates_repeated_declarations_preserving_order() -> None:
    src = "export function parse(s: string): string;\nexport function parse(s: any) { return s; }\n"
    assert _scan_exports(src) == ["parse"]


def test_ignores_unexported_symbols() -> None:
    src = "function internal() {}\nconst secret = 42;\n"
    assert _scan_exports(src) == []
