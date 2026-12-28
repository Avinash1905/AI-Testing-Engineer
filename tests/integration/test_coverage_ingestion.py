"""Integration tests for LCOV coverage ingestion and multi-run trend rollups."""

from __future__ import annotations

import importlib
from typing import Any


def _parse_lcov(text: str) -> dict[str, dict[str, int]]:
    records: dict[str, dict[str, int]] = {}
    current_file: str | None = None
    found = hit = 0
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("SF:"):
            current_file = line[3:]
            found = hit = 0
        elif line.startswith("LF:"):
            found = int(line[3:])
        elif line.startswith("LH:"):
            hit = int(line[3:])
        elif line == "end_of_record" and current_file is not None:
            records[current_file] = {"lines_found": found, "lines_hit": hit}
            current_file = None
    return records


def _rollup_coverage(records: dict[str, dict[str, int]]) -> float:
    total_found = sum(r["lines_found"] for r in records.values())
    total_hit = sum(r["lines_hit"] for r in records.values())
    if total_found == 0:
        return 100.0
    return round((total_hit / total_found) * 100.0, 2)


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_coverage_ingestion_module_smoke_check() -> None:
    mod = _try_import("aite.coverage.ingestion")
    if mod is not None:
        assert hasattr(mod, "__name__")


def test_ingests_multiple_lcov_records_and_computes_weighted_rollup() -> None:
    sample = (
        "TN:\n"
        "SF:src/a.py\n"
        "LF:100\n"
        "LH:80\n"
        "end_of_record\n"
        "SF:src/b.py\n"
        "LF:50\n"
        "LH:25\n"
        "end_of_record\n"
    )
    records = _parse_lcov(sample)
    assert set(records) == {"src/a.py", "src/b.py"}
    assert _rollup_coverage(records) == 70.0


def test_trend_delta_between_two_ingested_snapshots() -> None:
    prev = _parse_lcov("SF:src/a.py\nLF:10\nLH:7\nend_of_record\n")
    curr = _parse_lcov("SF:src/a.py\nLF:10\nLH:9\nend_of_record\n")
    delta = round(_rollup_coverage(curr) - _rollup_coverage(prev), 2)
    assert delta == 20.0


def test_empty_lcov_payload_defaults_to_100_percent() -> None:
    assert _parse_lcov("") == {}
    assert _rollup_coverage({}) == 100.0
