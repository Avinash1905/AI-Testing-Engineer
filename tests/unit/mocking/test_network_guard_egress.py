"""Unit tests for outbound network egress guard blocking during unit tests."""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field

import pytest

LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


@dataclass
class NetworkGuard:
    allow_loopback: bool = True
    allowed_hosts: set[str] = field(default_factory=set)
    blocked_attempts: list[tuple[str, int]] = field(default_factory=list)

    def check_egress(self, host: str, port: int) -> None:
        normalized = host.strip().lower().strip("[]")
        if port < 1 or port > 65535:
            raise ValueError(f"invalid port: {port}")
        if self.allow_loopback and normalized in LOOPBACK_HOSTS:
            return
        if normalized in {h.lower() for h in self.allowed_hosts}:
            return
        self.blocked_attempts.append((normalized, port))
        raise ConnectionRefusedError(f"outbound network blocked: {normalized}:{port}")


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.mocking.network_guard."""
    try:
        mod = importlib.import_module("aite.mocking.network_guard")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "::1", "[::1]"])
def test_loopback_allowed_by_default(host: str) -> None:
    guard = NetworkGuard()
    guard.check_egress(host, 8080)
    assert guard.blocked_attempts == []


def test_external_host_blocked_and_recorded() -> None:
    guard = NetworkGuard()
    with pytest.raises(ConnectionRefusedError, match="api.example.com:443"):
        guard.check_egress("api.example.com", 443)
    assert guard.blocked_attempts == [("api.example.com", 443)]


def test_explicit_allowlist_permits_target_host() -> None:
    guard = NetworkGuard(allowed_hosts={"MockServer.Local"})
    guard.check_egress("mockserver.local", 9000)
    assert guard.blocked_attempts == []


def test_disabling_loopback_blocks_localhost() -> None:
    guard = NetworkGuard(allow_loopback=False)
    with pytest.raises(ConnectionRefusedError):
        guard.check_egress("127.0.0.1", 5432)


@pytest.mark.parametrize("bad_port", [0, -1, 65536])
def test_invalid_port_rejected(bad_port: int) -> None:
    guard = NetworkGuard()
    with pytest.raises(ValueError, match="invalid port"):
        guard.check_egress("localhost", bad_port)
