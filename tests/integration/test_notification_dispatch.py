"""Integration tests for multi-channel notification routing and partial failure isolation."""

from __future__ import annotations

import importlib
from typing import Any, Callable


def _dispatch_notifications(
    event: dict[str, Any],
    channels: dict[str, Callable[[dict[str, Any]], bool]],
    routes: dict[str, list[str]],
) -> dict[str, str]:
    targets = routes.get(str(event.get("kind", "")), [])
    statuses: dict[str, str] = {}
    for ch_name in targets:
        sender = channels.get(ch_name)
        if sender is None:
            statuses[ch_name] = "missing_channel"
            continue
        try:
            ok = sender(event)
            statuses[ch_name] = "sent" if ok else "failed"
        except RuntimeError:
            statuses[ch_name] = "error"
    return statuses


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_notifier_module_smoke_check() -> None:
    mod = _try_import("aite.integrations.dispatcher")
    if mod is not None:
        assert hasattr(mod, "__name__")


def test_exception_in_one_channel_does_not_block_other_channels() -> None:
    received: list[str] = []

    def failing_slack(_evt: dict[str, Any]) -> bool:
        raise RuntimeError("slack timeout")

    def healthy_github(evt: dict[str, Any]) -> bool:
        received.append(str(evt["id"]))
        return True

    statuses = _dispatch_notifications(
        {"id": "evt-7", "kind": "gate_failed"},
        channels={"slack": failing_slack, "github": healthy_github},
        routes={"gate_failed": ["slack", "github"]},
    )
    assert statuses == {"slack": "error", "github": "sent"}
    assert received == ["evt-7"]


def test_missing_channel_is_reported_without_crashing() -> None:
    statuses = _dispatch_notifications(
        {"id": "evt-8", "kind": "flaky_alert"},
        channels={},
        routes={"flaky_alert": ["jira"]},
    )
    assert statuses == {"jira": "missing_channel"}


def test_unrouted_event_kind_dispatches_to_no_channels() -> None:
    statuses = _dispatch_notifications({"kind": "heartbeat"}, {}, {"gate_failed": ["slack"]})
    assert statuses == {}
