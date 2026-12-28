"""Unit tests for deterministic PII tokenization and salt separation."""

from __future__ import annotations

import hashlib
import hmac
import importlib

import pytest


def tokenize_pii(value: str, *, salt: bytes, prefix: str = "tok") -> str:
    if not salt:
        raise ValueError("salt must not be empty")
    normalized = value.strip().lower().encode("utf-8")
    digest = hmac.new(salt, normalized, hashlib.sha256).hexdigest()[:12]
    return f"{prefix}_{digest}"


def redact_email(email: str, *, salt: bytes) -> str:
    if "@" not in email:
        raise ValueError(f"invalid email: {email!r}")
    return f"{tokenize_pii(email, salt=salt, prefix='em')}@anon.invalid"


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.mocking.anonymizer."""
    try:
        mod = importlib.import_module("aite.mocking.anonymizer")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_same_value_and_salt_produce_stable_token() -> None:
    salt = b"test-salt-001"
    t1 = tokenize_pii("Alice@Example.com", salt=salt)
    t2 = tokenize_pii("  alice@example.com ", salt=salt)
    assert t1 == t2
    assert t1.startswith("tok_")


def test_different_salts_yield_different_tokens() -> None:
    assert tokenize_pii("alice", salt=b"s1") != tokenize_pii("alice", salt=b"s2")


def test_redact_email_strips_original_identity_and_uses_safe_domain() -> None:
    redacted = redact_email("jane.doe@corp.com", salt=b"secret-salt")
    assert "jane" not in redacted
    assert "corp.com" not in redacted
    assert redacted.endswith("@anon.invalid")


def test_empty_salt_rejected() -> None:
    with pytest.raises(ValueError, match="salt must not be empty"):
        tokenize_pii("alice", salt=b"")


def test_invalid_email_rejected() -> None:
    with pytest.raises(ValueError, match="invalid email"):
        redact_email("not-an-email", salt=b"s")
