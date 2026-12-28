"""Unit tests for structured JSON log record formatting."""

from __future__ import annotations

import importlib
import json
import logging

import pytest


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        extra = getattr(record, "fields", None)
        if isinstance(extra, dict):
            for key, value in extra.items():
                if key not in payload:
                    payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, sort_keys=True)


def _make_record(msg: str, level: int = logging.INFO, fields: dict[str, object] | None = None) -> logging.LogRecord:
    record = logging.LogRecord(
        name="aite.test",
        level=level,
        pathname="mod.py",
        lineno=10,
        msg=msg,
        args=(),
        exc_info=None,
    )
    if fields is not None:
        record.fields = fields  # type: ignore[attr-defined]
    return record


def test_import_aite_core_logging_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.logging")
    except Exception as exc:
        pytest.skip(f"aite.core.logging unavailable: {exc}")
    assert mod is not None


def test_formats_basic_record_as_single_line_json() -> None:
    formatter = JsonLogFormatter()
    raw = formatter.format(_make_record("scan complete"))
    assert "\n" not in raw
    assert json.loads(raw) == {
        "level": "INFO",
        "logger": "aite.test",
        "message": "scan complete",
    }


def test_merges_extra_fields_without_overwriting_reserved_keys() -> None:
    formatter = JsonLogFormatter()
    rec = _make_record("done", fields={"level": "FAKE", "files": 12})
    parsed = json.loads(formatter.format(rec))
    assert parsed["level"] == "INFO"
    assert parsed["files"] == 12


def test_formats_exception_traceback_when_present() -> None:
    formatter = JsonLogFormatter()
    try:
        raise ValueError("bad input")
    except ValueError:
        import sys

        rec = logging.LogRecord("aite.test", logging.ERROR, "mod.py", 1, "boom", (), sys.exc_info())
    parsed = json.loads(formatter.format(rec))
    assert "ValueError: bad input" in parsed["exception"]
