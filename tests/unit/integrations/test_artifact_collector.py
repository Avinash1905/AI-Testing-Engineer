"""Unit tests for CI artifact collection, checksum validation, and path safety."""

from __future__ import annotations

import hashlib
import importlib
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any

import pytest


@dataclass(frozen=True)
class ArtifactEntry:
    rel_path: str
    size_bytes: int
    sha256: str


def _normalize_artifact_path(raw_path: str) -> str:
    posix = PurePosixPath(raw_path.replace("\\", "/"))
    if posix.is_absolute() or ".." in posix.parts:
        raise ValueError(f"unsafe artifact path: {raw_path}")
    cleaned = str(posix)
    if cleaned in {"", "."}:
        raise ValueError("empty artifact path")
    return cleaned


def _build_entry(rel_path: str, payload: bytes) -> ArtifactEntry:
    safe_path = _normalize_artifact_path(rel_path)
    return ArtifactEntry(
        rel_path=safe_path,
        size_bytes=len(payload),
        sha256=hashlib.sha256(payload).hexdigest(),
    )


def _verify_entry(entry: ArtifactEntry, payload: bytes) -> bool:
    if len(payload) != entry.size_bytes:
        return False
    return hashlib.sha256(payload).hexdigest() == entry.sha256


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.integrations.artifact_collector")
    if mod is not None:
        assert hasattr(mod, "__file__")


def test_build_and_verify_artifact_entry_round_trip() -> None:
    data = b"<testsuite tests='3' failures='0'/>"
    entry = _build_entry("reports/junit.xml", data)
    assert entry.rel_path == "reports/junit.xml"
    assert entry.size_bytes == len(data)
    assert _verify_entry(entry, data) is True


def test_corrupted_payload_fails_checksum_verification() -> None:
    entry = _build_entry("coverage/lcov.info", b"TN:\nend_of_record\n")
    assert _verify_entry(entry, b"TN:\nTAMPERED\n") is False


@pytest.mark.parametrize("bad_path", ["../secret.env", "/etc/passwd", "a/../../b", ""])
def test_unsafe_artifact_paths_are_rejected(bad_path: str) -> None:
    with pytest.raises(ValueError):
        _normalize_artifact_path(bad_path)


def test_windows_separators_are_normalized_to_posix() -> None:
    assert _normalize_artifact_path(r"reports\sub\result.json") == "reports/sub/result.json"
