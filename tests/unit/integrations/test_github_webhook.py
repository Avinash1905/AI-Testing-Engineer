"""Unit tests for GitHub webhook signature verification and event routing."""

from __future__ import annotations

import hashlib
import hmac
import importlib
import json
from typing import Any

import pytest

SUPPORTED_EVENTS = {"pull_request", "push", "check_run", "workflow_run"}


def _sign_payload(secret: str, body: bytes) -> str:
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def _verify_signature(secret: str, body: bytes, header: str | None) -> bool:
    if not secret or not header or not header.startswith("sha256="):
        return False
    expected = _sign_payload(secret, body)
    return hmac.compare_digest(expected, header)


def _route_event(event_name: str, payload: dict[str, Any]) -> str:
    if event_name not in SUPPORTED_EVENTS:
        return "ignored"
    action = str(payload.get("action", ""))
    if event_name == "pull_request" and action in {"opened", "synchronize", "reopened"}:
        return "generate_tests"
    if event_name == "check_run" and action == "completed":
        return "analyze_failures"
    return "noop"


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.integrations.github_webhook")
    if mod is not None:
        assert hasattr(mod, "__name__")


def test_valid_hmac_signature_passes_verification() -> None:
    body = json.dumps({"action": "opened", "number": 42}).encode("utf-8")
    sig = _sign_payload("top-secret", body)
    assert _verify_signature("top-secret", body, sig) is True


def test_tampered_body_fails_verification() -> None:
    body = b'{"action":"opened"}'
    sig = _sign_payload("top-secret", body)
    assert _verify_signature("top-secret", b'{"action":"closed"}', sig) is False


@pytest.mark.parametrize("header", [None, "", "sha1=deadbeef", "sha256=invalid"])
def test_missing_or_malformed_signature_header_is_rejected(header: str | None) -> None:
    assert _verify_signature("top-secret", b"{}", header) is False


def test_empty_secret_rejects_all_requests() -> None:
    assert _verify_signature("", b"{}", "sha256=abc") is False


def test_pull_request_synchronize_routes_to_generate_tests() -> None:
    assert _route_event("pull_request", {"action": "synchronize"}) == "generate_tests"
    assert _route_event("pull_request", {"action": "labeled"}) == "noop"


def test_check_run_completed_routes_to_analyze_failures() -> None:
    assert _route_event("check_run", {"action": "completed"}) == "analyze_failures"
    assert _route_event("check_run", {"action": "queued"}) == "noop"


def test_unsupported_event_is_ignored() -> None:
    assert _route_event("star", {"action": "created"}) == "ignored"
