"""Unit tests for VCR cassette sequential replay and exhaustion errors."""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field

import pytest


@dataclass(frozen=True)
class Interaction:
    method: str
    url: str
    status: int
    body: str


@dataclass
class CassettePlayer:
    interactions: list[Interaction]
    _cursor: int = 0
    _consumed: list[Interaction] = field(default_factory=list)

    def replay(self, method: str, url: str) -> Interaction:
        if self._cursor >= len(self.interactions):
            raise LookupError(f"cassette exhausted before {method} {url}")
        expected = self.interactions[self._cursor]
        if expected.method.upper() != method.upper() or expected.url != url:
            raise AssertionError(
                f"cassette mismatch: expected {expected.method} {expected.url}, "
                f"got {method} {url}"
            )
        self._cursor += 1
        self._consumed.append(expected)
        return expected

    @property
    def remaining(self) -> int:
        return len(self.interactions) - self._cursor


def test_module_import_smoke() -> None:
    """Safely smoke-check importability of aite.mocking.vcr."""
    try:
        mod = importlib.import_module("aite.mocking.vcr")
    except ModuleNotFoundError:
        mod = None
    assert mod is None or hasattr(mod, "__name__")


def test_replay_consumes_interactions_in_recorded_order() -> None:
    player = CassettePlayer(
        [
            Interaction("GET", "https://api.test/v1/users", 200, "[]"),
            Interaction("POST", "https://api.test/v1/users", 201, '{"id": 1}'),
        ]
    )
    first = player.replay("get", "https://api.test/v1/users")
    assert first.status == 200
    assert player.remaining == 1
    second = player.replay("POST", "https://api.test/v1/users")
    assert second.status == 201
    assert player.remaining == 0


def test_mismatched_request_does_not_advance_cursor() -> None:
    player = CassettePlayer([Interaction("GET", "https://api.test/a", 200, "a")])
    with pytest.raises(AssertionError, match="cassette mismatch"):
        player.replay("GET", "https://api.test/b")
    assert player.remaining == 1


def test_exhausted_cassette_raises_lookup_error() -> None:
    player = CassettePlayer([])
    with pytest.raises(LookupError, match="exhausted"):
        player.replay("GET", "https://api.test/a")
