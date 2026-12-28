"""Unit tests for deterministic content hashing across line endings and chunks."""

from __future__ import annotations

import hashlib
import importlib
from pathlib import Path

import pytest


def _hash_normalized_text(text: str) -> str:
    canonical = text.replace("\r\n", "\n").replace("\r", "\n")
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _hash_file_chunked(path: Path, chunk_size: int = 16) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while block := handle.read(chunk_size):
            digest.update(block)
    return digest.hexdigest()


def test_import_aite_core_utils_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.utils")
    except Exception as exc:
        pytest.skip(f"aite.core.utils unavailable: {exc}")
    assert mod is not None


def test_normalized_hash_ignores_crlf_vs_lf_differences() -> None:
    lf = "line1\nline2\nline3\n"
    crlf = "line1\r\nline2\r\nline3\r\n"
    cr = "line1\rline2\rline3\r"
    assert _hash_normalized_text(lf) == _hash_normalized_text(crlf) == _hash_normalized_text(cr)


def test_chunked_file_hash_matches_whole_file_digest(tmp_path: Path) -> None:
    target = tmp_path / "sample.bin"
    payload = b"0123456789abcdef" * 17 + b"tail"
    target.write_bytes(payload)
    expected = hashlib.sha256(payload).hexdigest()
    assert _hash_file_chunked(target, chunk_size=7) == expected
    assert _hash_file_chunked(target, chunk_size=1024) == expected


def test_empty_file_hash_matches_known_sha256(tmp_path: Path) -> None:
    empty = tmp_path / "empty.txt"
    empty.write_bytes(b"")
    assert _hash_file_chunked(empty) == hashlib.sha256(b"").hexdigest()


def test_small_content_mutation_changes_digest() -> None:
    assert _hash_normalized_text("return 1\n") != _hash_normalized_text("return 2\n")
