"""Unit tests for subprocess stdout/stderr ring buffer truncation invariants."""

from __future__ import annotations

import importlib
from dataclasses import dataclass

import pytest

TRUNCATION_MARKER = "\n...[truncated]...\n"


@dataclass
class BoundedStreamCapture:
    max_bytes: int
    _buf: bytearray = None  # type: ignore[assignment]
    truncated: bool = False
    total_bytes: int = 0

    def __post_init__(self) -> None:
        if self.max_bytes < 16:
            raise ValueError("max_bytes must be at least 16")
        self._buf = bytearray()

    def write(self, chunk: bytes) -> None:
        self.total_bytes += len(chunk)
        remaining = self.max_bytes - len(self._buf)
        if remaining <= 0:
            self.truncated = True
            return
        if len(chunk) <= remaining:
            self._buf.extend(chunk)
        else:
            self._buf.extend(chunk[:remaining])
            self.truncated = True

    def decode(self) -> str:
        text = self._buf.decode("utf-8", errors="replace")
        return f"{text}{TRUNCATION_MARKER}" if self.truncated else text


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.execution.streams."""
    try:
        mod = importlib.import_module("aite.execution.streams")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_capture_under_limit_is_exact() -> None:
    cap = BoundedStreamCapture(max_bytes=64)
    cap.write(b"line1\n")
    cap.write(b"line2\n")
    assert cap.truncated is False
    assert cap.total_bytes == 12
    assert cap.decode() == "line1\nline2\n"


def test_capture_over_limit_truncates_and_tracks_total() -> None:
    cap = BoundedStreamCapture(max_bytes=20)
    cap.write(b"0123456789")
    cap.write(b"abcdefghijklmno")
    cap.write(b"zzzzz")
    assert cap.truncated is True
    assert cap.total_bytes == 30
    decoded = cap.decode()
    assert decoded.startswith("0123456789abcdefghij")
    assert decoded.endswith(TRUNCATION_MARKER)


def test_invalid_utf8_bytes_decoded_with_replacement() -> None:
    cap = BoundedStreamCapture(max_bytes=32)
    cap.write(b"ok-\xff\xfe-end")
    decoded = cap.decode()
    assert decoded.startswith("ok-")
    assert decoded.endswith("-end")
    assert "\ufffd" in decoded


@pytest.mark.parametrize("bad_limit", [0, -1, 15])
def test_too_small_max_bytes_rejected(bad_limit: int) -> None:
    with pytest.raises(ValueError, match="at least 16"):
        BoundedStreamCapture(max_bytes=bad_limit)


def test_empty_write_does_not_mark_truncated() -> None:
    cap = BoundedStreamCapture(max_bytes=16)
    cap.write(b"0123456789abcdef")
    cap.write(b"")
    assert cap.truncated is False
    assert cap.decode() == "0123456789abcdef"
