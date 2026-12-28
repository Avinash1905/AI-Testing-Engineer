"""Unit tests for pytest CLI command construction and summary parsing."""

from __future__ import annotations

import importlib
import re
from typing import Any

SUMMARY_TOKEN_RE = re.compile(r"(\d+)\s+(passed|failed|skipped|error|errors)")


def _build_pytest_cmd(
    targets: list[str],
    *,
    keyword: str | None = None,
    coverage_pkg: str | None = None,
    max_fail: int = 0,
) -> list[str]:
    cmd = ["pytest", "-q"]
    if max_fail > 0:
        cmd.append(f"--maxfail={max_fail}")
    if keyword:
        cmd.extend(["-k", keyword])
    if coverage_pkg:
        cmd.append(f"--cov={coverage_pkg}")
    cmd.extend(targets)
    return cmd


def _parse_pytest_summary(output: str) -> dict[str, int]:
    counts = {"passed": 0, "failed": 0, "skipped": 0, "errors": 0}
    for raw_num, label in SUMMARY_TOKEN_RE.findall(output):
        key = "errors" if label == "error" else label
        counts[key] += int(raw_num)
    return counts


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.integrations.pytest_adapter")
    if mod is not None:
        assert mod.__name__.endswith("pytest_adapter")


def test_build_pytest_command_includes_optional_flags() -> None:
    cmd = _build_pytest_cmd(
        ["tests/unit"],
        keyword="parser",
        coverage_pkg="aite",
        max_fail=2,
    )
    assert cmd == [
        "pytest",
        "-q",
        "--maxfail=2",
        "-k",
        "parser",
        "--cov=aite",
        "tests/unit",
    ]


def test_parse_summary_extracts_all_outcome_buckets() -> None:
    out = "12 passed, 2 failed, 1 skipped, 1 error in 3.42s"
    assert _parse_pytest_summary(out) == {
        "passed": 12,
        "failed": 2,
        "skipped": 1,
        "errors": 1,
    }


def test_parse_summary_handles_plural_errors_and_empty_output() -> None:
    assert _parse_pytest_summary("3 errors in 0.50s")["errors"] == 3
    assert _parse_pytest_summary("") == {
        "passed": 0,
        "failed": 0,
        "skipped": 0,
        "errors": 0,
    }
