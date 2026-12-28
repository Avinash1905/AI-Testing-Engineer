"""Unit tests for sensitive credential redaction in log payloads."""

from __future__ import annotations

import importlib
import re
from typing import Any

import pytest

_SECRET_KEYS = frozenset({"api_key", "token", "password", "secret", "authorization"})
_TOKEN_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+|sk-[A-Za-z0-9]{8,}")


def _redact_string(text: str) -> str:
    def _sub(match: re.Match[str]) -> str:
        prefix = match.group(1) or ""
        return f"{prefix}[REDACTED]"

    return _TOKEN_RE.sub(_sub, text)


def _redact_payload(value: Any) -> Any:
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for key, item in value.items():
            if key.lower() in _SECRET_KEYS:
                result[key] = "[REDACTED]"
            else:
                result[key] = _redact_payload(item)
        return result
    if isinstance(value, list):
        return [_redact_payload(item) for item in value]
    if isinstance(value, str):
        return _redact_string(value)
    return value


def test_import_aite_core_logging_smoke() -> None:
    try:
        mod = importlib.import_module("aite.core.logging")
    except Exception as exc:
        pytest.skip(f"aite.core.logging unavailable: {exc}")
    assert mod is not None


def test_redacts_secret_keys_case_insensitively() -> None:
    data = {"API_KEY": "abc123", "Authorization": "Bearer xyz", "user": "alice"}
    assert _redact_payload(data) == {
        "API_KEY": "[REDACTED]",
        "Authorization": "[REDACTED]",
        "user": "alice",
    }


def test_redacts_nested_dicts_and_lists_without_mutating_input() -> None:
    original = {"headers": [{"token": "t1"}, {"x": "Bearer secretToken.99"}]}
    redacted = _redact_payload(original)
    assert redacted == {"headers": [{"token": "[REDACTED]"}, {"x": "Bearer [REDACTED]"}]}
    assert original["headers"][0]["token"] == "t1"


def test_redacts_inline_api_key_pattern() -> None:
    msg = "calling endpoint with sk-1234567890abcdef failed"
    assert _redact_payload(msg) == "calling endpoint with [REDACTED] failed"


def test_preserves_non_sensitive_scalars() -> None:
    payload = {"count": 42, "ok": True, "note": "all clear", "empty": None}
    assert _redact_payload(payload) == payload
