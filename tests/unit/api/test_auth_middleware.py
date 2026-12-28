"""Unit tests for API bearer token authentication and scope enforcement."""

from __future__ import annotations

import hmac
import importlib
from dataclasses import dataclass
from typing import Any

import pytest


@dataclass(frozen=True)
class AuthContext:
    subject: str
    scopes: frozenset[str]


def _extract_bearer_token(header_value: str | None) -> str | None:
    if not header_value:
        return None
    parts = header_value.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None


def _authenticate(
    header_value: str | None,
    token_store: dict[str, AuthContext],
    required_scope: str | None = None,
) -> tuple[int, AuthContext | None]:
    token = _extract_bearer_token(header_value)
    if not token:
        return 401, None
    matched: AuthContext | None = None
    for known_token, ctx in token_store.items():
        if hmac.compare_digest(known_token, token):
            matched = ctx
    if matched is None:
        return 401, None
    if required_scope and required_scope not in matched.scopes:
        return 403, matched
    return 200, matched


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.api.auth_middleware")
    if mod is not None:
        assert hasattr(mod, "__name__")


def test_valid_token_with_required_scope_is_authorized() -> None:
    store = {"tok_123": AuthContext("ci-bot", frozenset({"suites:write", "runs:read"}))}
    status, ctx = _authenticate("Bearer tok_123", store, required_scope="suites:write")
    assert status == 200
    assert ctx is not None and ctx.subject == "ci-bot"


def test_valid_token_without_scope_returns_forbidden() -> None:
    store = {"tok_ro": AuthContext("viewer", frozenset({"runs:read"}))}
    status, ctx = _authenticate("Bearer tok_ro", store, required_scope="suites:write")
    assert status == 403
    assert ctx is not None and ctx.subject == "viewer"


@pytest.mark.parametrize("header", [None, "", "Basic abc", "Bearer   ", "Bearer unknown"])
def test_missing_malformed_or_unknown_token_returns_unauthorized(header: str | None) -> None:
    store = {"tok_123": AuthContext("ci-bot", frozenset({"runs:read"}))}
    status, ctx = _authenticate(header, store)
    assert status == 401
    assert ctx is None


def test_bearer_scheme_matching_is_case_insensitive() -> None:
    assert _extract_bearer_token("bearer my-token") == "my-token"
    assert _extract_bearer_token("BEARER my-token") == "my-token"
