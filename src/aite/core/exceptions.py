"""Structured exception hierarchy with error codes and diagnostic context."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ErrorCode(str, Enum):
    """Stable machine-readable codes attached to ``AiteError`` instances."""

    INTERNAL = "AITE_INTERNAL"
    CONFIG_INVALID = "AITE_CONFIG_INVALID"
    CONFIG_NOT_FOUND = "AITE_CONFIG_NOT_FOUND"
    VALIDATION_FAILED = "AITE_VALIDATION_FAILED"
    DISCOVERY_FAILED = "AITE_DISCOVERY_FAILED"
    PARSE_FAILED = "AITE_PARSE_FAILED"
    UNSUPPORTED_LANGUAGE = "AITE_UNSUPPORTED_LANGUAGE"
    GRAPH_CYCLE = "AITE_GRAPH_CYCLE"
    EXECUTION_FAILED = "AITE_EXECUTION_FAILED"
    EXECUTION_TIMEOUT = "AITE_EXECUTION_TIMEOUT"
    REGISTRY_ERROR = "AITE_REGISTRY_ERROR"
    PLUGIN_NOT_FOUND = "AITE_PLUGIN_NOT_FOUND"
    DUPLICATE_PLUGIN = "AITE_DUPLICATE_PLUGIN"
    RESOLUTION_FAILED = "AITE_RESOLUTION_FAILED"
    CIRCUIT_OPEN = "AITE_CIRCUIT_OPEN"
    RETRY_EXHAUSTED = "AITE_RETRY_EXHAUSTED"
    RATE_LIMITED = "AITE_RATE_LIMITED"
    CACHE_ERROR = "AITE_CACHE_ERROR"
    TELEMETRY_ERROR = "AITE_TELEMETRY_ERROR"
    PATH_TRAVERSAL = "AITE_PATH_TRAVERSAL"


@dataclass(frozen=True, slots=True)
class ErrorDetail:
    """Structured detail item describing a specific failure reason."""

    field: str
    message: str
    value: Any = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"field": self.field, "message": self.message}
        if self.value is not None:
            payload["value"] = repr(self.value)
        if self.metadata:
            payload["metadata"] = dict(self.metadata)
        return payload


class AiteError(Exception):
    """Base exception for all AI-Testing-Engineer errors.

    Carries a stable ``code``, optional ``context`` dictionary, ``details``
    tuple, and a ``retryable`` hint for resilience layers.
    """

    default_code: ErrorCode = ErrorCode.INTERNAL
    default_retryable: bool = False

    def __init__(
        self,
        message: str,
        *,
        code: ErrorCode | None = None,
        context: Mapping[str, Any] | None = None,
        details: tuple[ErrorDetail, ...] = (),
        retryable: bool | None = None,
        cause: BaseException | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code if code is not None else self.default_code
        self.context: dict[str, Any] = dict(context) if context else {}
        self.details: tuple[ErrorDetail, ...] = tuple(details)
        self.retryable = self.default_retryable if retryable is None else retryable
        if cause is not None:
            self.__cause__ = cause

    def to_dict(self) -> dict[str, Any]:
        """Serialize the exception for structured logging or API responses."""
        payload: dict[str, Any] = {
            "error": self.__class__.__name__,
            "code": self.code.value,
            "message": self.message,
            "retryable": self.retryable,
        }
        if self.context:
            payload["context"] = self.context
        if self.details:
            payload["details"] = [detail.to_dict() for detail in self.details]
        if self.__cause__ is not None:
            payload["cause"] = f"{type(self.__cause__).__name__}: {self.__cause__}"
        return payload

    def with_context(self, **extra: Any) -> AiteError:
        """Return this exception after merging additional context keys."""
        self.context.update(extra)
        return self

    def __str__(self) -> str:
        if not self.context:
            return f"[{self.code.value}] {self.message}"
        ctx = ", ".join(f"{k}={v!r}" for k, v in sorted(self.context.items()))
        return f"[{self.code.value}] {self.message} ({ctx})"


class ConfigurationError(AiteError):
    """Raised when configuration values or files are invalid."""

    default_code = ErrorCode.CONFIG_INVALID


class ConfigNotFoundError(ConfigurationError):
    """Raised when an explicitly requested configuration file is missing."""

    default_code = ErrorCode.CONFIG_NOT_FOUND


class ValidationError(AiteError):
    """Raised when user or domain input fails schema or invariant validation."""

    default_code = ErrorCode.VALIDATION_FAILED


class PathSecurityError(ValidationError):
    """Raised when a resolved path escapes an allowed workspace root."""

    default_code = ErrorCode.PATH_TRAVERSAL


class DiscoveryError(AiteError):
    """Raised when repository scanning or indexing fails."""

    default_code = ErrorCode.DISCOVERY_FAILED


class ParseError(DiscoveryError):
    """Raised when a source file cannot be parsed into symbols."""

    default_code = ErrorCode.PARSE_FAILED


class UnsupportedLanguageError(DiscoveryError):
    """Raised when no scanner supports a requested language or extension."""

    default_code = ErrorCode.UNSUPPORTED_LANGUAGE


class DependencyCycleError(DiscoveryError):
    """Raised when a cycle blocks topological processing."""

    default_code = ErrorCode.GRAPH_CYCLE


class ExecutionError(AiteError):
    """Raised when a test run or subprocess execution fails unexpectedly."""

    default_code = ErrorCode.EXECUTION_FAILED
    default_retryable = True


class ExecutionTimeoutError(ExecutionError):
    """Raised when an operation exceeds its configured timeout budget."""

    default_code = ErrorCode.EXECUTION_TIMEOUT
    default_retryable = True


class RegistryError(AiteError):
    """Base error for plugin registry and dependency injection failures."""

    default_code = ErrorCode.REGISTRY_ERROR


class PluginNotFoundError(RegistryError):
    """Raised when a requested plugin key is not registered."""

    default_code = ErrorCode.PLUGIN_NOT_FOUND


class DuplicatePluginError(RegistryError):
    """Raised when registering a plugin key that already exists."""

    default_code = ErrorCode.DUPLICATE_PLUGIN


class DependencyResolutionError(RegistryError):
    """Raised when a DI container cannot satisfy a dependency request."""

    default_code = ErrorCode.RESOLUTION_FAILED


class ResilienceError(AiteError):
    """Base error raised by retry, rate-limiter, and circuit-breaker guards."""

    default_code = ErrorCode.RETRY_EXHAUSTED


class CircuitOpenError(ResilienceError):
    """Raised when a call is rejected because a circuit breaker is open."""

    default_code = ErrorCode.CIRCUIT_OPEN
    default_retryable = True


class RetryExhaustedError(ResilienceError):
    """Raised after exhausting all retry attempts for an operation."""

    default_code = ErrorCode.RETRY_EXHAUSTED


class RateLimitExceededError(ResilienceError):
    """Raised when a caller cannot acquire a token within the budget."""

    default_code = ErrorCode.RATE_LIMITED
    default_retryable = True


class CacheError(AiteError):
    """Raised when reading, writing, or validating cache entries fails."""

    default_code = ErrorCode.CACHE_ERROR


class TelemetryError(AiteError):
    """Raised when exporting metrics or trace spans fails."""

    default_code = ErrorCode.TELEMETRY_ERROR


def is_retryable(exc: BaseException) -> bool:
    """Return True if ``exc`` is marked retryable or is a transient OS error."""
    if isinstance(exc, AiteError):
        return exc.retryable
    return isinstance(exc, (TimeoutError, ConnectionError))


def format_error_chain(exc: BaseException) -> list[dict[str, Any]]:
    """Flatten an exception and its ``__cause__`` chain into dictionaries."""
    chain: list[dict[str, Any]] = []
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, AiteError):
            chain.append(current.to_dict())
        else:
            chain.append({"error": type(current).__name__, "message": str(current)})
        current = current.__cause__
    return chain


__all__ = [
    "AiteError",
    "CacheError",
    "CircuitOpenError",
    "ConfigNotFoundError",
    "ConfigurationError",
    "DependencyCycleError",
    "DependencyResolutionError",
    "DiscoveryError",
    "DuplicatePluginError",
    "ErrorCode",
    "ErrorDetail",
    "ExecutionError",
    "ExecutionTimeoutError",
    "ParseError",
    "PathSecurityError",
    "PluginNotFoundError",
    "RateLimitExceededError",
    "RegistryError",
    "ResilienceError",
    "RetryExhaustedError",
    "TelemetryError",
    "UnsupportedLanguageError",
    "ValidationError",
    "format_error_chain",
    "is_retryable",
]
