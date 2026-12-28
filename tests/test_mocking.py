"""Tests for stubbing, sandboxing, and payload anonymization."""

from __future__ import annotations

import importlib
import re
from pathlib import Path
from unittest.mock import MagicMock


def _redact_email(text: str) -> str:
    return re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "[REDACTED_EMAIL]", text)


def test_stub_callable_records_invocations() -> None:
    stub = MagicMock(return_value={"status": "stubbed"})
    assert stub("GET", "/users") == {"status": "stubbed"}
    stub.assert_called_once_with("GET", "/users")


def test_sandbox_workspace_isolation(tmp_path: Path) -> None:
    sandbox = tmp_path / "sandbox"
    sandbox.mkdir()
    artifact = sandbox / "output.txt"
    artifact.write_text("isolated", encoding="utf-8")
    assert artifact.read_text(encoding="utf-8") == "isolated"
    assert not (tmp_path / "output.txt").exists()


def test_anonymizer_redacts_email_addresses() -> None:
    raw = "contact alice.smith@example.com for trace logs"
    sanitized = _redact_email(raw)
    assert "alice.smith@example.com" not in sanitized
    assert "[REDACTED_EMAIL]" in sanitized


def test_optional_mocking_module_import_safe() -> None:
    try:
        mod = importlib.import_module("aite.mocking")
    except ImportError:
        return
    assert mod is not None
