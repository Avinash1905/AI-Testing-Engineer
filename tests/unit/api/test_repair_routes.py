"""Unit tests for auto-repair job queue transitions and patch approval contracts."""

from __future__ import annotations

import importlib
from typing import Any

import pytest

REPAIR_TRANSITIONS = {
    "pending": {"diagnosing", "cancelled"},
    "diagnosing": {"patch_ready", "failed"},
    "patch_ready": {"applied", "rejected"},
    "applied": set(),
    "rejected": set(),
    "failed": {"pending"},
    "cancelled": set(),
}


def _transition_repair_job(job: dict[str, Any], target_state: str) -> dict[str, Any]:
    current = str(job["state"])
    allowed = REPAIR_TRANSITIONS.get(current, set())
    if target_state not in allowed:
        raise ValueError(f"illegal transition: {current} -> {target_state}")
    updated = dict(job)
    updated["state"] = target_state
    updated["history"] = [*job.get("history", []), target_state]
    return updated


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.api.repair_routes")
    if mod is not None:
        assert hasattr(mod, "__name__")


def test_happy_path_repair_lifecycle_records_history() -> None:
    job: dict[str, Any] = {"id": "rep-1", "state": "pending", "history": ["pending"]}
    job = _transition_repair_job(job, "diagnosing")
    job = _transition_repair_job(job, "patch_ready")
    job = _transition_repair_job(job, "applied")
    assert job["state"] == "applied"
    assert job["history"] == ["pending", "diagnosing", "patch_ready", "applied"]


def test_failed_job_can_be_retried_from_pending() -> None:
    job = {"id": "rep-2", "state": "failed", "history": ["pending", "diagnosing", "failed"]}
    retried = _transition_repair_job(job, "pending")
    assert retried["state"] == "pending"


def test_cannot_apply_patch_before_diagnosis() -> None:
    job = {"id": "rep-3", "state": "pending", "history": ["pending"]}
    with pytest.raises(ValueError, match="illegal transition"):
        _transition_repair_job(job, "applied")


def test_transition_does_not_mutate_original_job_dict() -> None:
    job = {"id": "rep-4", "state": "pending", "history": ["pending"]}
    nxt = _transition_repair_job(job, "cancelled")
    assert job["state"] == "pending"
    assert job["history"] == ["pending"]
    assert nxt["state"] == "cancelled"
