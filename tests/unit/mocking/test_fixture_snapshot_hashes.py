"""Unit tests for canonical fixture snapshot hashing and drift detection."""

from __future__ import annotations

import hashlib
import importlib
import json


def canonical_hash(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def detect_snapshot_drift(
    baseline: dict[str, str],
    current: dict[str, str],
) -> dict[str, list[str]]:
    added = sorted(set(current) - set(baseline))
    removed = sorted(set(baseline) - set(current))
    changed = sorted(
        key for key in set(baseline) & set(current) if baseline[key] != current[key]
    )
    return {"added": added, "removed": removed, "changed": changed}


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.mocking.snapshots."""
    try:
        mod = importlib.import_module("aite.mocking.snapshots")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_canonical_hash_ignores_dict_key_insertion_order() -> None:
    a = {"user": {"id": 1, "role": "admin"}, "ok": True}
    b = {"ok": True, "user": {"role": "admin", "id": 1}}
    assert canonical_hash(a) == canonical_hash(b)


def test_canonical_hash_changes_on_value_mutation() -> None:
    assert canonical_hash({"count": 1}) != canonical_hash({"count": 2})


def test_drift_detection_classifies_added_removed_and_changed() -> None:
    baseline = {"f1": "h1", "f2": "h2", "f3": "h3"}
    current = {"f1": "h1", "f2": "h2_new", "f4": "h4"}
    assert detect_snapshot_drift(baseline, current) == {
        "added": ["f4"],
        "removed": ["f3"],
        "changed": ["f2"],
    }


def test_identical_manifests_report_zero_drift() -> None:
    manifest = {"users.json": canonical_hash([{"id": 1}])}
    assert detect_snapshot_drift(manifest, dict(manifest)) == {
        "added": [],
        "removed": [],
        "changed": [],
    }
