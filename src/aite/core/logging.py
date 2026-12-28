"""Structured logging utilities with contextvar-based correlation propagation."""

from __future__ import annotations

import contextvars
import json
import logging
import sys
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Final, TextIO

_correlation_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "aite_correlation_id", default=None
)
_trace_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "aite_trace_id", default=None
)
_bound_fields: contextvars.ContextVar[dict[str, Any]] = contextvars.ContextVar(
    "aite_bound_fields", default={}
)

_RESERVED_LOG_ATTRS: Final[frozenset[str]] = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "thread",
        "threadName",
        "taskName",
        "correlation_id",
        "trace_id",
        "structured_fields",
    }
)


def new_correlation_id() -> str:
    """Generate a compact hex correlation identifier."""
    return uuid.uuid4().hex[:16]


def get_correlation_id() -> str | None:
    """Return the active correlation ID for the current execution context."""
    return _correlation_id.get()


def get_trace_id() -> str | None:
    """Return the active trace ID for the current execution context."""
    return _trace_id.get()


def get_bound_fields() -> dict[str, Any]:
    """Return a shallow copy of structured fields bound to this context."""
    return dict(_bound_fields.get())


@contextmanager
def correlation_context(
    correlation_id: str | None = None,
    *,
    trace_id: str | None = None,
    **fields: Any,
) -> Iterator[str]:
    """Bind a correlation ID, optional trace ID, and extra fields for a block."""
    cid = correlation_id or get_correlation_id() or new_correlation_id()
    tok_cid = _correlation_id.set(cid)
    tok_tid = _trace_id.set(trace_id if trace_id is not None else get_trace_id())
    merged = {**_bound_fields.get(), **fields}
    tok_fields = _bound_fields.set(merged)
    try:
        yield cid
    finally:
        _correlation_id.reset(tok_cid)
        _trace_id.reset(tok_tid)
        _bound_fields.reset(tok_fields)


@contextmanager
def bind_fields(**fields: Any) -> Iterator[None]:
    """Temporarily attach extra structured key/value fields to log records."""
    merged = {**_bound_fields.get(), **fields}
    token = _bound_fields.set(merged)
    try:
        yield
    finally:
        _bound_fields.reset(token)


class CorrelationFilter(logging.Filter):
    """Inject active correlation context metadata onto every ``LogRecord``."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.correlation_id = get_correlation_id() or "-"
        record.trace_id = get_trace_id() or "-"
        extras: dict[str, Any] = dict(_bound_fields.get())
        for key, value in record.__dict__.items():
            if key not in _RESERVED_LOG_ATTRS and not key.startswith("_"):
                extras[key] = value
        record.structured_fields = extras
        return True


class JSONLogFormatter(logging.Formatter):
    """Serialize log records into single-line UTF-8 JSON objects."""

    def __init__(self, *, service_name: str = "aite") -> None:
        super().__init__()
        self._service_name = service_name

    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat()
        payload: dict[str, Any] = {
            "timestamp": timestamp,
            "level": record.levelname,
            "service": self._service_name,
            "logger": record.name,
            "message": record.getMessage(),
            "correlation_id": getattr(record, "correlation_id", "-"),
        }
        trace = getattr(record, "trace_id", "-")
        if trace and trace != "-":
            payload["trace_id"] = trace

        fields: Mapping[str, Any] | None = getattr(record, "structured_fields", None)
        if fields:
            payload["fields"] = dict(fields)

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        if record.stack_info:
            payload["stack"] = self.formatStack(record.stack_info)

        return json.dumps(payload, default=str, ensure_ascii=False)


class ConsoleLogFormatter(logging.Formatter):
    """Human-readable log formatter including correlation ID and bound fields."""

    def __init__(self, *, include_fields: bool = True) -> None:
        super().__init__(datefmt="%Y-%m-%d %H:%M:%S")
        self._include_fields = include_fields

    def format(self, record: logging.LogRecord) -> str:
        ts = self.formatTime(record, self.datefmt)
        cid = getattr(record, "correlation_id", "-")
        base = f"{ts} | {record.levelname:<8} | {cid:<16} | {record.name}: {record.getMessage()}"
        fields: Mapping[str, Any] | None = getattr(record, "structured_fields", None)
        if self._include_fields and fields:
            rendered = " ".join(f"{k}={v!r}" for k, v in sorted(fields.items()))
            base = f"{base} [{rendered}]"
        if record.exc_info:
            base = f"{base}\n{self.formatException(record.exc_info)}"
        return base


def configure_logging(
    *,
    level: str | int = logging.INFO,
    json_output: bool = False,
    service_name: str = "aite",
    stream: TextIO | None = None,
    logger_name: str = "aite",
    propagate: bool = False,
) -> logging.Logger:
    """Configure the package logger with correlation injection and formatting."""
    logger = logging.getLogger(logger_name)
    resolved_level = logging.getLevelName(level.upper()) if isinstance(level, str) else level
    if not isinstance(resolved_level, int):
        raise ValueError(f"Unknown log level: {level!r}")

    logger.setLevel(resolved_level)
    logger.propagate = propagate
    logger.handlers.clear()

    handler = logging.StreamHandler(stream if stream is not None else sys.stderr)
    handler.setLevel(resolved_level)
    handler.addFilter(CorrelationFilter())
    handler.setFormatter(
        JSONLogFormatter(service_name=service_name)
        if json_output
        else ConsoleLogFormatter()
    )
    logger.addHandler(handler)
    return logger


def get_logger(name: str = "aite") -> logging.Logger:
    """Return a logger scoped under the ``aite`` namespace."""
    if name == "aite" or name.startswith("aite."):
        return logging.getLogger(name)
    return logging.getLogger(f"aite.{name}")


def log_event(
    logger: logging.Logger,
    level: int,
    event: str,
    /,
    **fields: Any,
) -> None:
    """Emit a structured event message with arbitrary key-value context."""
    extra = {"event": event, **fields}
    logger.log(level, event, extra=extra)


__all__ = [
    "ConsoleLogFormatter",
    "CorrelationFilter",
    "JSONLogFormatter",
    "bind_fields",
    "configure_logging",
    "correlation_context",
    "get_bound_fields",
    "get_correlation_id",
    "get_logger",
    "get_trace_id",
    "log_event",
    "new_correlation_id",
]
