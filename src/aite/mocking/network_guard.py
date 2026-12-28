"""Outbound network policy evaluator and socket-level interceptor for tests."""

from __future__ import annotations

import fnmatch
import ipaddress
import socket
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Sequence


class NetworkPolicyError(RuntimeError):
    """Raised when a test attempts an outbound network connection disallowed by policy."""

    def __init__(self, host: str, port: int, reason: str) -> None:
        self.host = host
        self.port = port
        self.reason = reason
        super().__init__(f"Blocked outbound connection to {host}:{port} ({reason})")


@dataclass(frozen=True, slots=True)
class NetworkAccessEvent:
    """Audit record describing a single evaluated outbound connection attempt."""

    host: str
    port: int
    allowed: bool
    reason: str
    timestamp: float = field(default_factory=time.time)


def _is_loopback_host(host: str) -> bool:
    normalized = host.strip().lower().strip("[]")
    if normalized in {"localhost", "127.0.0.1", "::1"}:
        return True
    try:
        addr = ipaddress.ip_address(normalized)
        return addr.is_loopback
    except ValueError:
        return False


def _matches_any(host: str, patterns: Sequence[str]) -> bool:
    lower = host.strip().lower().strip("[]")
    return any(fnmatch.fnmatch(lower, pattern.strip().lower()) for pattern in patterns)


@dataclass(frozen=True, slots=True)
class NetworkPolicy:
    """Declarative allow/deny policy for outbound connections."""

    allow_loopback: bool = True
    allowed_hosts: frozenset[str] = field(default_factory=frozenset)
    blocked_hosts: frozenset[str] = field(default_factory=frozenset)
    allowed_ports: frozenset[int] | None = None
    dry_run: bool = False

    def evaluate(self, host: str, port: int) -> tuple[bool, str]:
        """Return ``(allowed, reason)`` for an attempted connection to ``(host, port)``."""
        if _matches_any(host, tuple(self.blocked_hosts)):
            return False, "host_explicitly_blocked"
        if self.allowed_ports is not None and port not in self.allowed_ports:
            return False, f"port_{port}_not_allowlisted"
        if self.allow_loopback and _is_loopback_host(host):
            return True, "loopback_allowed"
        if _matches_any(host, tuple(self.allowed_hosts)):
            return True, "host_allowlisted"
        return False, "outbound_disabled"


class NetworkGuard:
    """Context manager intercepting ``socket.create_connection`` and ``socket.socket.connect``."""

    def __init__(self, policy: NetworkPolicy | None = None) -> None:
        self._policy = policy or NetworkPolicy()
        self._lock = threading.Lock()
        self._events: list[NetworkAccessEvent] = []
        self._orig_create_connection: Any = None
        self._orig_connect: Any = None
        self._active = False

    @property
    def policy(self) -> NetworkPolicy:
        return self._policy

    @property
    def events(self) -> tuple[NetworkAccessEvent, ...]:
        with self._lock:
            return tuple(self._events)

    def blocked_events(self) -> tuple[NetworkAccessEvent, ...]:
        with self._lock:
            return tuple(e for e in self._events if not e.allowed)

    def check(self, host: str, port: int) -> bool:
        """Evaluate ``(host, port)``, record the event, and raise if denied."""
        allowed, reason = self._policy.evaluate(host, port)
        event = NetworkAccessEvent(host=host, port=port, allowed=allowed, reason=reason)
        with self._lock:
            self._events.append(event)
        if not allowed and not self._policy.dry_run:
            raise NetworkPolicyError(host=host, port=port, reason=reason)
        return allowed

    @staticmethod
    def _extract_host_port(address: Any) -> tuple[str, int] | None:
        if isinstance(address, tuple) and len(address) >= 2:
            host, port = address[0], address[1]
            if isinstance(host, (str, bytes)):
                decoded = host.decode("utf-8", errors="replace") if isinstance(host, bytes) else host
                return decoded, int(port)
        return None

    def activate(self) -> NetworkGuard:
        """Install socket monkeypatches to enforce the configured network policy."""
        if self._active:
            return self
        self._orig_create_connection = socket.create_connection
        self._orig_connect = socket.socket.connect
        guard = self

        def _guarded_create_connection(
            address: tuple[str, int],
            *args: Any,
            **kwargs: Any,
        ) -> socket.socket:
            parsed = guard._extract_host_port(address)
            if parsed is not None:
                guard.check(parsed[0], parsed[1])
            return guard._orig_create_connection(address, *args, **kwargs)

        def _guarded_connect(sock: socket.socket, address: Any) -> Any:
            if sock.family in {socket.AF_INET, socket.AF_INET6}:
                parsed = guard._extract_host_port(address)
                if parsed is not None:
                    guard.check(parsed[0], parsed[1])
            return guard._orig_connect(sock, address)

        socket.create_connection = _guarded_create_connection  # type: ignore[assignment]
        socket.socket.connect = _guarded_connect  # type: ignore[method-assign]
        self._active = True
        return self

    def deactivate(self) -> None:
        """Restore original socket functions if currently active."""
        if not self._active:
            return
        if self._orig_create_connection is not None:
            socket.create_connection = self._orig_create_connection
        if self._orig_connect is not None:
            socket.socket.connect = self._orig_connect
        self._active = False

    def clear_events(self) -> None:
        """Clear recorded network access events."""
        with self._lock:
            self._events.clear()

    def __enter__(self) -> NetworkGuard:
        return self.activate()

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.deactivate()
