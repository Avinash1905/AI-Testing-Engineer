"""Programmable HTTP stub router with optional ephemeral loopback server."""

from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Mapping, Pattern, Sequence
from urllib.parse import parse_qs, urlsplit

from aite.mocking.base import CallLedger


@dataclass(frozen=True, slots=True)
class StubRequest:
    """Normalized HTTP request evaluated by :class:`HttpStubRouter`."""

    method: str
    path: str
    query: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    headers: Mapping[str, str] = field(default_factory=dict)
    body: bytes = b""

    def header(self, name: str, default: str | None = None) -> str | None:
        """Case-insensitive header lookup."""
        target = name.lower()
        for key, value in self.headers.items():
            if key.lower() == target:
                return value
        return default

    def json(self) -> Any:
        """Decode request body as JSON."""
        return json.loads(self.body.decode("utf-8"))

    @classmethod
    def from_url(
        cls,
        method: str,
        url: str,
        headers: Mapping[str, str] | None = None,
        body: bytes | str = b"",
    ) -> StubRequest:
        parts = urlsplit(url)
        query = {k: tuple(v) for k, v in parse_qs(parts.query).items()}
        payload = body.encode("utf-8") if isinstance(body, str) else body
        return cls(
            method=method.upper(),
            path=parts.path or "/",
            query=query,
            headers=dict(headers or {}),
            body=payload,
        )


@dataclass(frozen=True, slots=True)
class StubResponse:
    """HTTP response returned by a matched stub route."""

    status: int = 200
    body: bytes = b""
    headers: Mapping[str, str] = field(default_factory=dict)

    @classmethod
    def json_response(
        cls,
        payload: Any,
        status: int = 200,
        headers: Mapping[str, str] | None = None,
    ) -> StubResponse:
        merged = {"Content-Type": "application/json"}
        if headers:
            merged.update(headers)
        encoded = json.dumps(payload).encode("utf-8")
        return cls(status=status, body=encoded, headers=merged)

    @classmethod
    def text(
        cls,
        content: str,
        status: int = 200,
        headers: Mapping[str, str] | None = None,
    ) -> StubResponse:
        merged = {"Content-Type": "text/plain; charset=utf-8"}
        if headers:
            merged.update(headers)
        return cls(status=status, body=content.encode("utf-8"), headers=merged)


ResponseSource = StubResponse | Callable[[StubRequest], StubResponse] | Sequence[StubResponse]


@dataclass(slots=True)
class StubRoute:
    """Single route matcher and response producer."""

    method: str
    path_pattern: str | Pattern[str]
    response: ResponseSource
    required_headers: Mapping[str, str] = field(default_factory=dict)
    required_query: Mapping[str, str] = field(default_factory=dict)
    _compiled: Pattern[str] = field(init=False, repr=False)
    _cursor: int = field(default=0, init=False, repr=False)
    hit_count: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        self.method = self.method.upper()
        if isinstance(self.path_pattern, str):
            self._compiled = re.compile(rf"^{re.escape(self.path_pattern)}$")
        else:
            self._compiled = self.path_pattern

    def matches(self, request: StubRequest) -> bool:
        """Return True if ``request`` satisfies method, path, header, and query rules."""
        if self.method != "*" and request.method.upper() != self.method:
            return False
        if self._compiled.search(request.path) is None:
            return False
        for key, expected in self.required_headers.items():
            if request.header(key) != expected:
                return False
        for key, expected in self.required_query.items():
            values = request.query.get(key)
            if not values or expected not in values:
                return False
        return True

    def respond(self, request: StubRequest) -> StubResponse:
        """Produce the next response and increment the route hit count."""
        self.hit_count += 1
        source = self.response
        if isinstance(source, StubResponse):
            return source
        if callable(source):
            return source(request)
        if not source:
            raise ValueError("Response sequence must not be empty")
        idx = min(self._cursor, len(source) - 1)
        self._cursor += 1
        return source[idx]


class HttpStubRouter:
    """Programmable route table matching incoming requests and logging calls."""

    def __init__(self, ledger: CallLedger | None = None, strict: bool = True) -> None:
        self._routes: list[StubRoute] = []
        self._ledger = ledger or CallLedger()
        self._strict = strict
        self._lock = threading.Lock()

    @property
    def ledger(self) -> CallLedger:
        return self._ledger

    @property
    def routes(self) -> tuple[StubRoute, ...]:
        return tuple(self._routes)

    def register(
        self,
        method: str,
        path_pattern: str | Pattern[str],
        response: ResponseSource,
        required_headers: Mapping[str, str] | None = None,
        required_query: Mapping[str, str] | None = None,
    ) -> StubRoute:
        """Register a stub route and return the created :class:`StubRoute`."""
        route = StubRoute(
            method=method,
            path_pattern=path_pattern,
            response=response,
            required_headers=dict(required_headers or {}),
            required_query=dict(required_query or {}),
        )
        with self._lock:
            self._routes.append(route)
        return route

    def get(self, path_pattern: str | Pattern[str], response: ResponseSource) -> StubRoute:
        return self.register("GET", path_pattern, response)

    def post(self, path_pattern: str | Pattern[str], response: ResponseSource) -> StubRoute:
        return self.register("POST", path_pattern, response)

    def dispatch(self, request: StubRequest) -> StubResponse:
        """Match ``request`` against registered routes (last match wins for overrides)."""
        with self._lock:
            for route in reversed(self._routes):
                if route.matches(request):
                    response = route.respond(request)
                    self._ledger.record(
                        target=f"{request.method} {request.path}",
                        args=(request,),
                        return_value=response,
                    )
                    return response

        status = 599 if self._strict else 404
        response = StubResponse.json_response(
            {"error": "unmatched_stub_route", "method": request.method, "path": request.path},
            status=status,
        )
        self._ledger.record(
            target=f"{request.method} {request.path}",
            args=(request,),
            return_value=response,
        )
        return response

    def reset(self) -> None:
        """Clear all registered routes and recorded ledger entries."""
        with self._lock:
            self._routes.clear()
        self._ledger.clear()


class HttpStubServer:
    """Context-managed loopback HTTP server delegating requests to an :class:`HttpStubRouter`."""

    def __init__(self, router: HttpStubRouter, host: str = "127.0.0.1", port: int = 0) -> None:
        self._router = router
        self._host = host
        self._port = port
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        if self._server is None:
            raise RuntimeError("HttpStubServer is not running")
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    def start(self) -> HttpStubServer:
        router = self._router

        class _Handler(BaseHTTPRequestHandler):
            def _handle(self) -> None:
                length = int(self.headers.get("Content-Length", "0") or 0)
                body = self.rfile.read(length) if length > 0 else b""
                req = StubRequest.from_url(
                    method=self.command,
                    url=self.path,
                    headers=dict(self.headers.items()),
                    body=body,
                )
                resp = router.dispatch(req)
                self.send_response(resp.status)
                for key, value in resp.headers.items():
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(resp.body)))
                self.end_headers()
                if resp.body:
                    self.wfile.write(resp.body)

            def do_GET(self) -> None:
                self._handle()

            def do_POST(self) -> None:
                self._handle()

            def do_PUT(self) -> None:
                self._handle()

            def do_DELETE(self) -> None:
                self._handle()

            def do_PATCH(self) -> None:
                self._handle()

            def log_message(self, format: str, *args: object) -> None:
                return

        self._server = ThreadingHTTPServer((self._host, self._port), _Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def __enter__(self) -> HttpStubServer:
        return self.start()

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.stop()
