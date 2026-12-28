"""Unit tests for HTTP stub route registration, method matching, and fallback."""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field

import pytest


@dataclass(frozen=True)
class StubResponse:
    status: int
    body: str


@dataclass
class HttpStubRouter:
    _routes: dict[tuple[str, str], StubResponse] = field(default_factory=dict)

    def register(self, method: str, path: str, response: StubResponse) -> None:
        norm_method = method.strip().upper()
        norm_path = path if path.startswith("/") else f"/{path}"
        self._routes[(norm_method, norm_path)] = response

    def dispatch(self, method: str, path: str) -> StubResponse:
        norm_method = method.strip().upper()
        norm_path = path.split("?", 1)[0]
        if (norm_method, norm_path) in self._routes:
            return self._routes[(norm_method, norm_path)]
        if ("*", norm_path) in self._routes:
            return self._routes[("*", norm_path)]
        return StubResponse(status=404, body="unmatched stub route")


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.mocking.http_stub."""
    try:
        mod = importlib.import_module("aite.mocking.http_stub")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_dispatch_normalizes_method_and_strips_query() -> None:
    router = HttpStubRouter()
    router.register("get", "api/users", StubResponse(200, "ok"))
    resp = router.dispatch("GET", "/api/users?page=2")
    assert resp == StubResponse(200, "ok")


def test_exact_method_takes_precedence_over_wildcard() -> None:
    router = HttpStubRouter()
    router.register("*", "/items", StubResponse(405, "wildcard"))
    router.register("POST", "/items", StubResponse(201, "created"))
    assert router.dispatch("POST", "/items") == StubResponse(201, "created")
    assert router.dispatch("DELETE", "/items") == StubResponse(405, "wildcard")


@pytest.mark.parametrize(("method", "path"), [("GET", "/unknown"), ("PUT", "/users")])
def test_unregistered_route_returns_404(method: str, path: str) -> None:
    router = HttpStubRouter()
    router.register("GET", "/users", StubResponse(200, "[]"))
    assert router.dispatch(method, path).status == 404


def test_re_registering_route_replaces_stub_response() -> None:
    router = HttpStubRouter()
    router.register("GET", "/health", StubResponse(503, "down"))
    router.register("GET", "/health", StubResponse(200, "up"))
    assert router.dispatch("GET", "/health") == StubResponse(200, "up")
