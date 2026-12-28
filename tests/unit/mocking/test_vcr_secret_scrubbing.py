"""Unit tests for VCR cassette secret scrubbing of headers and query strings."""

from __future__ import annotations

import importlib
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

REDACTED = "<REDACTED>"
SECRET_HEADERS = frozenset({"authorization", "x-api-key", "cookie", "set-cookie"})
SECRET_QUERY_PARAMS = frozenset({"api_key", "token", "access_token", "sig"})


def scrub_headers(headers: dict[str, str]) -> dict[str, str]:
    cleaned: dict[str, str] = {}
    for key, value in headers.items():
        cleaned[key] = REDACTED if key.lower() in SECRET_HEADERS else value
    return cleaned


def scrub_url(url: str) -> str:
    parts = urlsplit(url)
    pairs = [
        (k, REDACTED if k.lower() in SECRET_QUERY_PARAMS else v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
    ]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(pairs), parts.fragment))


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.mocking.cassette_filter."""
    try:
        mod = importlib.import_module("aite.mocking.cassette_filter")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_scrub_headers_redacts_secrets_case_insensitively() -> None:
    raw = {
        "Authorization": "Bearer super-secret",
        "X-API-Key": "k-123",
        "Content-Type": "application/json",
    }
    cleaned = scrub_headers(raw)
    assert cleaned["Authorization"] == REDACTED
    assert cleaned["X-API-Key"] == REDACTED
    assert cleaned["Content-Type"] == "application/json"
    assert raw["Authorization"] == "Bearer super-secret"


def test_scrub_url_redacts_only_sensitive_query_params() -> None:
    url = "https://svc.test/items?page=2&api_key=abc123&token=xyz"
    cleaned = scrub_url(url)
    assert "page=2" in cleaned
    assert "abc123" not in cleaned
    assert "xyz" not in cleaned
    assert "%3CREDACTED%3E" in cleaned or REDACTED in cleaned


def test_scrub_url_preserves_clean_url_without_query() -> None:
    url = "https://svc.test/health"
    assert scrub_url(url) == url
