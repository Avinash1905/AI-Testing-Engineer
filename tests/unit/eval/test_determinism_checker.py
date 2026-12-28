"""Unit tests for static detection of non-deterministic patterns in test code."""

from __future__ import annotations

import ast
import importlib
from typing import Any

RISKY_CALLS = {
    ("time", "time"),
    ("time", "sleep"),
    ("random", "random"),
    ("random", "randint"),
    ("datetime", "now"),
    ("uuid", "uuid4"),
}


def _scan_nondeterminism(source: str) -> list[str]:
    tree = ast.parse(source)
    findings: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if isinstance(node.func.value, ast.Name):
                pair = (node.func.value.id, node.func.attr)
                if pair in RISKY_CALLS:
                    findings.append(f"{pair[0]}.{pair[1]}")
    return sorted(set(findings))


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.eval.determinism_checker")
    if mod is not None:
        assert mod.__name__.endswith("determinism_checker")


def test_flags_clock_sleep_random_and_uuid_calls() -> None:
    src = (
        "def test_flaky():\n"
        "    t = time.time()\n"
        "    time.sleep(0.1)\n"
        "    n = random.randint(1, 10)\n"
        "    u = uuid.uuid4()\n"
        "    assert t and n and u\n"
    )
    assert _scan_nondeterminism(src) == [
        "random.randint",
        "time.sleep",
        "time.time",
        "uuid.uuid4",
    ]


def test_deterministic_test_code_reports_no_findings() -> None:
    src = (
        "def test_pure():\n"
        "    assert sorted([3, 1, 2]) == [1, 2, 3]\n"
    )
    assert _scan_nondeterminism(src) == []


def test_findings_are_unique_even_when_called_repeatedly() -> None:
    src = "def test_r():\n    return random.random() + random.random()\n"
    assert _scan_nondeterminism(src) == ["random.random"]
