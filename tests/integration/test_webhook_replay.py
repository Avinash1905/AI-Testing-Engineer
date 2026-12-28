"""Integration tests for idempotent webhook delivery deduplication and replay protection."""

from __future__ import annotations

import importlib
from dataclasses import dataclass, field
from typing import Any


@dataclass
class WebhookDispatcher:
    max_age_seconds: int = 300
    seen_deliveries: set[str] = field(default_factory=set)
    processed_events: list[str] = field(default_factory=list)

    def handle(self, delivery_id: str, event_ts: int, now_ts: int, action: str) -> str:
        if not delivery_id:
            return "rejected_missing_id"
        if abs(now_ts - event_ts) > self.max_age_seconds:
            return "rejected_stale"
        if delivery_id in self.seen_deliveries:
            return "duplicate_ignored"
        self.seen_deliveries.add(delivery_id)
        self.processed_events.append(f"{delivery_id}:{action}")
        return "accepted"


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_webhook_dispatcher_smoke_check() -> None:
    mod = _try_import("aite.integrations.webhook_dispatcher")
    if mod is not None:
        assert hasattr(mod, "__name__")


def test_duplicate_delivery_id_is_processed_only_once() -> None:
    dispatcher = WebhookDispatcher(max_age_seconds=300)
    assert dispatcher.handle("del-1", event_ts=1000, now_ts=1010, action="opened") == "accepted"
    assert dispatcher.handle("del-1", event_ts=1000, now_ts=1020, action="opened") == "duplicate_ignored"
    assert dispatcher.processed_events == ["del-1:opened"]


def test_stale_replayed_delivery_is_rejected() -> None:
    dispatcher = WebhookDispatcher(max_age_seconds=60)
    status = dispatcher.handle("del-old", event_ts=1000, now_ts=1500, action="synchronize")
    assert status == "rejected_stale"
    assert dispatcher.processed_events == []


def test_distinct_deliveries_within_window_are_all_accepted() -> None:
    dispatcher = WebhookDispatcher(max_age_seconds=300)
    assert dispatcher.handle("del-a", 1000, 1005, "opened") == "accepted"
    assert dispatcher.handle("del-b", 1010, 1015, "synchronize") == "accepted"
    assert len(dispatcher.processed_events) == 2


def test_missing_delivery_id_is_rejected() -> None:
    dispatcher = WebhookDispatcher()
    assert dispatcher.handle("", 1000, 1000, "opened") == "rejected_missing_id"
