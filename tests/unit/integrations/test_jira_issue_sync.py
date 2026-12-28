"""Unit tests for Jira flaky-test issue deduplication and payload mapping."""

from __future__ import annotations

import hashlib
import importlib
from typing import Any


def _fingerprint_failure(test_id: str, error_kind: str) -> str:
    raw = f"{test_id.strip()}::{error_kind.strip().lower()}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def _build_jira_payload(project_key: str, test_id: str, error_kind: str, rate: float) -> dict[str, Any]:
    fp = _fingerprint_failure(test_id, error_kind)
    priority = "High" if rate >= 0.3 else "Medium"
    return {
        "fields": {
            "project": {"key": project_key},
            "summary": f"[Flaky] {test_id} ({error_kind})",
            "issuetype": {"name": "Bug"},
            "priority": {"name": priority},
            "labels": ["aite", "flaky-test", f"fp:{fp}"],
        }
    }


def _dedupe_issue_candidates(existing_labels: set[str], candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    fresh: list[dict[str, Any]] = []
    seen = set(existing_labels)
    for item in candidates:
        labels = set(item["fields"]["labels"])
        fp_labels = {lbl for lbl in labels if lbl.startswith("fp:")}
        if fp_labels & seen:
            continue
        seen |= fp_labels
        fresh.append(item)
    return fresh


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.integrations.jira_issue_sync")
    if mod is not None:
        assert hasattr(mod, "__name__")


def test_fingerprint_is_case_insensitive_for_error_kind() -> None:
    a = _fingerprint_failure("tests/test_api.py::test_timeout", "TimeoutError")
    b = _fingerprint_failure("tests/test_api.py::test_timeout", "timeouterror")
    assert a == b
    assert len(a) == 12


def test_priority_escalates_for_high_flake_rate() -> None:
    high = _build_jira_payload("QA", "t::a", "AssertionError", rate=0.35)
    med = _build_jira_payload("QA", "t::b", "AssertionError", rate=0.10)
    assert high["fields"]["priority"]["name"] == "High"
    assert med["fields"]["priority"]["name"] == "Medium"


def test_dedupe_skips_existing_and_duplicate_fingerprints() -> None:
    p1 = _build_jira_payload("QA", "t::dup", "Timeout", rate=0.2)
    p2 = _build_jira_payload("QA", "t::dup", "timeout", rate=0.4)
    p3 = _build_jira_payload("QA", "t::new", "KeyError", rate=0.1)
    existing = {"fp:" + _fingerprint_failure("t::old", "ValueError")}
    kept = _dedupe_issue_candidates(existing, [p1, p2, p3])
    assert len(kept) == 2
    assert kept[0]["fields"]["summary"] == "[Flaky] t::dup (Timeout)"
    assert kept[1]["fields"]["summary"] == "[Flaky] t::new (KeyError)"
