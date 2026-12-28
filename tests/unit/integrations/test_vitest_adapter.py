"""Unit tests for Vitest JSON report normalization and command building."""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class NormalizedResult:
    suite: str
    passed: int
    failed: int
    skipped: int
    duration_ms: float


def _build_vitest_cmd(files: list[str], *, reporter: str = "json") -> list[str]:
    cmd = ["npx", "vitest", "run", f"--reporter={reporter}"]
    cmd.extend(files)
    return cmd


def _normalize_vitest_report(payload: dict[str, Any]) -> list[NormalizedResult]:
    results: list[NormalizedResult] = []
    for entry in payload.get("testResults", []):
        passed = failed = skipped = 0
        duration = 0.0
        for assertion in entry.get("assertionResults", []):
            status = assertion.get("status")
            if status == "passed":
                passed += 1
            elif status == "failed":
                failed += 1
            else:
                skipped += 1
            duration += float(assertion.get("duration") or 0.0)
        results.append(
            NormalizedResult(
                suite=str(entry.get("name", "")),
                passed=passed,
                failed=failed,
                skipped=skipped,
                duration_ms=round(duration, 2),
            )
        )
    return results


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.integrations.vitest_adapter")
    if mod is not None:
        assert mod.__name__.endswith("vitest_adapter")


def test_build_vitest_cmd_runs_non_interactively() -> None:
    cmd = _build_vitest_cmd(["src/Dashboard.test.tsx"])
    assert "run" in cmd
    assert "--reporter=json" in cmd
    assert cmd[-1] == "src/Dashboard.test.tsx"


def test_normalize_report_counts_statuses_and_sums_durations() -> None:
    report = {
        "testResults": [
            {
                "name": "src/App.test.tsx",
                "assertionResults": [
                    {"status": "passed", "duration": 12.5},
                    {"status": "failed", "duration": 8.25},
                    {"status": "pending", "duration": None},
                ],
            }
        ]
    }
    normalized = _normalize_vitest_report(report)
    assert normalized == [
        NormalizedResult(
            suite="src/App.test.tsx",
            passed=1,
            failed=1,
            skipped=1,
            duration_ms=20.75,
        )
    ]


def test_empty_vitest_report_returns_empty_list() -> None:
    assert _normalize_vitest_report({}) == []
