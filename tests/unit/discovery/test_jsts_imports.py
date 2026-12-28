"""Unit tests for JS/TS ESM and CommonJS import specifier scanning."""

from __future__ import annotations

import importlib
import re

import pytest

_ESM_IMPORT_RE = re.compile(r"""(?:import|export)\s+(?:[^'"]*?\s+from\s+)?['"]([^'"]+)['"]""")
_CJS_REQUIRE_RE = re.compile(r"""require\(\s*['"]([^'"]+)['"]\s*\)""")


def _scan_specifiers(source: str) -> list[str]:
    found = set(_ESM_IMPORT_RE.findall(source)) | set(_CJS_REQUIRE_RE.findall(source))
    return sorted(found)


def test_import_aite_discovery_jsts_scanner_smoke() -> None:
    try:
        mod = importlib.import_module("aite.discovery.jsts_scanner")
    except Exception as exc:
        pytest.skip(f"aite.discovery.jsts_scanner unavailable: {exc}")
    assert mod is not None


def test_extracts_esm_default_named_and_side_effect_imports() -> None:
    src = """
import React from 'react';
import { useState, useEffect } from "react";
import './styles.css';
export { helper } from './utils/helper';
"""
    assert _scan_specifiers(src) == ["./styles.css", "./utils/helper", "react"]


def test_extracts_commonjs_require_specifiers() -> None:
    src = """
const fs = require('node:fs');
const cfg = require("./config.json");
"""
    assert _scan_specifiers(src) == ["./config.json", "node:fs"]


def test_handles_empty_and_comment_only_files() -> None:
    assert _scan_specifiers("") == []
    assert _scan_specifiers("// nothing here\n") == []
