"""FastAPI application factory for AI-Testing-Engineer (`aite`).

Guards `fastapi` and `uvicorn` imports so the package remains usable in
minimal environments without optional web dependencies.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from aite.api.middleware import InMemoryRateLimiter, register_middlewares

try:
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse

    FASTAPI_AVAILABLE = True
except ImportError:  # pragma: no cover - exercised in minimal installs
    FastAPI = None  # type: ignore[assignment]
    JSONResponse = None  # type: ignore[assignment]
    FASTAPI_AVAILABLE = False

APP_TITLE = "AI-Testing-Engineer API"
APP_VERSION = "0.1.0"
API_PREFIX = "/api/v1"


@dataclass
class FallbackRoute:
    """Route definition registered on `FallbackApp`."""

    method: str
    path: str
    handler: Callable[..., Any]


@dataclass
class FallbackApp:
    """Minimal route registry used when `fastapi` is not installed."""

    title: str = APP_TITLE
    version: str = APP_VERSION
    routes: List[FallbackRoute] = field(default_factory=list)
    state: Dict[str, Any] = field(default_factory=dict)

    def add_route(self, method: str, path: str, handler: Callable[..., Any]) -> None:
        self.routes.append(FallbackRoute(method=method.upper(), path=path, handler=handler))

    def get(self, path: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
            self.add_route("GET", path, func)
            return func

        return decorator

    def post(self, path: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
            self.add_route("POST", path, func)
            return func

        return decorator

    def dispatch(self, method: str, path: str, **kwargs: Any) -> Tuple[int, Any]:
        """Invoke a registered route synchronously for testing or local scripts."""
        target_method = method.upper()
        for route in self.routes:
            if route.method == target_method and route.path == path:
                return 200, route.handler(**kwargs)
        return 404, {"detail": f"Route not found: {target_method} {path}"}


def _health_payload(started_at: float) -> Dict[str, Any]:
    return {
        "status": "ok",
        "service": "aite",
        "version": APP_VERSION,
        "uptime_seconds": round(max(0.0, time.time() - started_at), 3),
        "fastapi_available": FASTAPI_AVAILABLE,
    }


def _mount_routers(app: Any) -> None:
    """Mount generate and runs routers when available."""
    try:
        from aite.api.routes_generate import register_generate_routes

        register_generate_routes(app, prefix=API_PREFIX)
    except ImportError:
        pass

    try:
        from aite.api.routes_runs import register_run_routes

        register_run_routes(app, prefix=API_PREFIX)
    except ImportError:
        pass


def create_app(
    *,
    title: str = APP_TITLE,
    version: str = APP_VERSION,
    cors_origins: Optional[List[str]] = None,
    rate_limit_per_minute: int = 120,
    enable_routers: bool = True,
) -> Any:
    """Create and configure the `aite` HTTP API application."""
    started_at = time.time()

    if FASTAPI_AVAILABLE and FastAPI is not None:
        app = FastAPI(title=title, version=version, docs_url="/docs", redoc_url="/redoc")
        app.state.started_at = started_at
        limiter: InMemoryRateLimiter = register_middlewares(
            app,
            cors_origins=cors_origins,
            rate_limit_per_minute=rate_limit_per_minute,
        )
        app.state.rate_limiter = limiter

        @app.get("/health", tags=["system"])
        async def health() -> Dict[str, Any]:
            return _health_payload(started_at)

        @app.get("/ready", tags=["system"])
        async def ready() -> Dict[str, Any]:
            return {"status": "ready", "version": version}

        @app.exception_handler(ValueError)
        async def value_error_handler(_request: Any, exc: ValueError) -> Any:
            return JSONResponse(status_code=400, content={"detail": str(exc)})

        if enable_routers:
            _mount_routers(app)
        return app

    fallback = FallbackApp(title=title, version=version)
    fallback.state["started_at"] = started_at
    fallback.state["rate_limiter"] = register_middlewares(
        fallback,
        cors_origins=cors_origins,
        rate_limit_per_minute=rate_limit_per_minute,
    )

    @fallback.get("/health")
    def health_fallback() -> Dict[str, Any]:
        return _health_payload(started_at)

    @fallback.get("/ready")
    def ready_fallback() -> Dict[str, Any]:
        return {"status": "ready", "version": version}

    if enable_routers:
        _mount_routers(fallback)
    return fallback


def run_server(host: str = "127.0.0.1", port: int = 8000, reload: bool = False) -> None:
    """Launch the ASGI server via `uvicorn` when installed."""
    try:
        import uvicorn
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "uvicorn is required to start the HTTP server. Install with `pip install aite[api]`."
        ) from exc

    uvicorn.run("aite.api.app:create_app", host=host, port=port, reload=reload, factory=True)
