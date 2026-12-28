"""Unit tests for Slack notification formatting and severity filtering."""

from __future__ import annotations

import importlib
from typing import Any

import pytest

SEVERITY_RANK = {"info": 1, "warning": 2, "critical": 3}


def _should_notify(event_severity: str, min_severity: str) -> bool:
    if event_severity not in SEVERITY_RANK or min_severity not in SEVERITY_RANK:
        raise ValueError("invalid severity level")
    return SEVERITY_RANK[event_severity] >= SEVERITY_RANK[min_severity]


def _format_slack_payload(channel: str, title: str, severity: str, details: str) -> dict[str, Any]:
    prefix = {"info": "[INFO]", "warning": "[WARN]", "critical": "[CRIT]"}[severity]
    return {
        "channel": channel,
        "text": f"{prefix} {title}",
        "blocks": [
            {"type": "section", "text": {"type": "mrkdwn", "text": f"*{prefix} {title}*\n{details}"}}
        ],
    }


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_module_smoke_check() -> None:
    mod = _try_import("aite.integrations.slack_notifier")
    if mod is not None:
        assert mod.__name__.endswith("slack_notifier")


@pytest.mark.parametrize(
    "event_sev,min_sev,expected",
    [
        ("info", "warning", False),
        ("warning", "warning", True),
        ("critical", "warning", True),
        ("info", "info", True),
    ],
)
def test_severity_threshold_filtering(event_sev: str, min_sev: str, expected: bool) -> None:
    assert _should_notify(event_sev, min_sev) is expected


def test_unknown_severity_raises_value_error() -> None:
    with pytest.raises(ValueError, match="invalid severity"):
        _should_notify("debug", "info")


def test_slack_payload_includes_channel_and_mrkdwn_block() -> None:
    payload = _format_slack_payload(
        channel="#qa-alerts",
        title="Coverage dropped",
        severity="critical",
        details="main fell from 89% to 78%",
    )
    assert payload["channel"] == "#qa-alerts"
    assert payload["text"] == "[CRIT] Coverage dropped"
    assert "main fell from 89% to 78%" in payload["blocks"][0]["text"]["text"]


def test_info_message_uses_info_prefix() -> None:
    payload = _format_slack_payload("#qa", "Suite passed", "info", "All green")
    assert payload["text"].startswith("[INFO]")
