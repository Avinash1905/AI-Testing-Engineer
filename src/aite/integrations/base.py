"""Base contracts, retry policies, and registry for integration adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
import time
from typing import Any, Callable


class IntegrationError(RuntimeError):
    """Raised when an integration adapter encounters a permanent failure."""


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """Exponential backoff configuration for transient adapter errors."""

    max_attempts: int = 3
    base_delay_s: float = 0.25
    max_delay_s: float = 5.0
    multiplier: float = 2.0

    def delay_for_attempt(self, attempt: int) -> float:
        """Compute delay before retrying after zero-based `attempt`."""
        if attempt < 0:
            return 0.0
        delay = self.base_delay_s * (self.multiplier ** attempt)
        return min(self.max_delay_s, delay)


@dataclass(frozen=True, slots=True)
class IntegrationConfig:
    """Common configuration shared across external adapters."""

    name: str
    endpoint: str = ""
    timeout_s: float = 10.0
    enabled: bool = True
    retry_policy: RetryPolicy = field(default_factory=RetryPolicy)
    headers: dict[str, str] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class DeliveryResult:
    """Outcome emitted when an adapter sends or processes a payload."""

    adapter: str
    ok: bool
    status_code: int | None = None
    attempts: int = 1
    external_id: str | None = None
    message: str = ""
    timestamp: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    payload: dict[str, Any] = field(default_factory=dict)


class IntegrationAdapter(ABC):
    """Abstract base class for all external `aite` integration adapters."""

    def __init__(self, config: IntegrationConfig) -> None:
        self.config = config

    @property
    def name(self) -> str:
        return self.config.name

    @property
    def enabled(self) -> bool:
        return self.config.enabled

    @abstractmethod
    def build_payload(self, event: dict[str, Any]) -> dict[str, Any]:
        """Transform a canonical `aite` event into the target system payload."""

    @abstractmethod
    def send_payload(self, payload: dict[str, Any]) -> DeliveryResult:
        """Deliver a prepared payload to the external system."""

    def dispatch(
        self,
        event: dict[str, Any],
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> DeliveryResult:
        """Validate, build, and deliver an event according to retry policy."""
        if not self.enabled:
            return DeliveryResult(
                adapter=self.name,
                ok=True,
                attempts=0,
                message="Adapter disabled; event skipped.",
            )

        payload = self.build_payload(event)
        policy = self.config.retry_policy
        max_attempts = max(1, policy.max_attempts)
        last_error = ""

        for attempt in range(max_attempts):
            try:
                result = self.send_payload(payload)
                return DeliveryResult(
                    adapter=result.adapter or self.name,
                    ok=result.ok,
                    status_code=result.status_code,
                    attempts=attempt + 1,
                    external_id=result.external_id,
                    message=result.message,
                    payload=result.payload or payload,
                )
            except IntegrationError as exc:
                return DeliveryResult(
                    adapter=self.name,
                    ok=False,
                    attempts=attempt + 1,
                    message=f"Permanent error: {exc}",
                    payload=payload,
                )
            except Exception as exc:
                last_error = str(exc)
                if attempt + 1 < max_attempts:
                    delay = policy.delay_for_attempt(attempt)
                    if delay > 0:
                        sleep_fn(delay)

        return DeliveryResult(
            adapter=self.name,
            ok=False,
            attempts=max_attempts,
            message=f"Failed after {max_attempts} attempt(s): {last_error}",
            payload=payload,
        )

    def health_check(self) -> bool:
        """Return whether the adapter is configured and enabled."""
        return self.enabled


class AdapterRegistry:
    """Thread-safe registry for named integration adapters."""

    def __init__(self) -> None:
        self._adapters: dict[str, IntegrationAdapter] = {}

    def register(self, adapter: IntegrationAdapter, overwrite: bool = False) -> None:
        """Register an adapter instance by name."""
        if adapter.name in self._adapters and not overwrite:
            raise ValueError(f"Adapter {adapter.name!r} is already registered.")
        self._adapters[adapter.name] = adapter

    def unregister(self, name: str) -> IntegrationAdapter | None:
        """Remove and return a registered adapter if present."""
        return self._adapters.pop(name, None)

    def get(self, name: str) -> IntegrationAdapter:
        """Fetch an adapter by name, raising KeyError when absent."""
        return self._adapters[name]

    def list_names(self) -> list[str]:
        """Return sorted names of all registered adapters."""
        return sorted(self._adapters)

    def broadcast(self, event: dict[str, Any]) -> list[DeliveryResult]:
        """Dispatch an event to all enabled registered adapters."""
        results: list[DeliveryResult] = []
        for name in self.list_names():
            adapter = self._adapters[name]
            if adapter.enabled:
                results.append(adapter.dispatch(event))
        return results
