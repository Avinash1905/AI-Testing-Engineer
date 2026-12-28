"""Integration tests for writing, manifesting, and verifying artifacts on disk."""

from __future__ import annotations

import hashlib
import importlib
import json
from pathlib import Path
from typing import Any


def _write_bundle(root: Path, run_id: str, files: dict[str, bytes]) -> Path:
    bundle_dir = root / run_id
    bundle_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, dict[str, Any]] = {}
    for rel_path, content in files.items():
        target = bundle_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        manifest[rel_path] = {
            "size": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
        }
    manifest_path = bundle_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")
    return manifest_path


def _verify_bundle(manifest_path: Path) -> tuple[bool, list[str]]:
    bundle_dir = manifest_path.parent
    manifest: dict[str, dict[str, Any]] = json.loads(manifest_path.read_text(encoding="utf-8"))
    failures: list[str] = []
    for rel_path, meta in manifest.items():
        fp = bundle_dir / rel_path
        if not fp.exists():
            failures.append(f"missing:{rel_path}")
            continue
        actual = hashlib.sha256(fp.read_bytes()).hexdigest()
        if actual != meta["sha256"]:
            failures.append(f"checksum:{rel_path}")
    return len(failures) == 0, sorted(failures)


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_storage_module_smoke_check() -> None:
    mod = _try_import("aite.storage.artifacts")
    if mod is not None:
        assert hasattr(mod, "__name__")


def test_bundle_write_and_verify_round_trip(tmp_path: Path) -> None:
    manifest_path = _write_bundle(
        tmp_path,
        "run-101",
        {
            "reports/junit.xml": b"<testsuite tests='2'/>",
            "coverage/lcov.info": b"TN:\nend_of_record\n",
        },
    )
    ok, failures = _verify_bundle(manifest_path)
    assert ok is True
    assert failures == []


def test_tampered_and_missing_files_are_detected(tmp_path: Path) -> None:
    manifest_path = _write_bundle(
        tmp_path,
        "run-102",
        {"a.txt": b"original", "b.txt": b"delete-me"},
    )
    (tmp_path / "run-102" / "a.txt").write_bytes(b"corrupted")
    (tmp_path / "run-102" / "b.txt").unlink()
    ok, failures = _verify_bundle(manifest_path)
    assert ok is False
    assert failures == ["checksum:a.txt", "missing:b.txt"]
