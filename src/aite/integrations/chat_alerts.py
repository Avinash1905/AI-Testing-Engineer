"""Slack Block Kit and Microsoft Teams Adaptive Card alert formatters."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from aite.integrations.base import DeliveryResult, IntegrationAdapter, IntegrationConfig

_SEVERITY_COLORS = {
    "critical": ("#d92d20", "Attention"),
    "high": ("#d92d20", "Attention"),
    "warning": ("#f79009", "Warning"),
    "medium": ("#f79009", "Warning"),
    "info": ("#1570ef", "Accent"),
    "ok": ("#12b76a", "Good"),
}


@dataclass(frozen=True, slots=True)
class TestAlert:
    """Canonical test notification payload before channel rendering."""

    title: str
    severity: str
    project: str
    summary: str
    passed: int = 0
    failed: int = 0
    flaky: int = 0
    branch: str = ""
    commit_sha: str = ""
    run_url: str = ""
    top_failures: tuple[str, ...] = ()


def format_slack_blocks(alert: TestAlert) -> dict[str, Any]:
    """Render a TestAlert as a Slack incoming-webhook Block Kit payload."""
    color, _ = _SEVERITY_COLORS.get(alert.severity.lower(), ("#667085", "Default"))
    header_text = f"[{alert.severity.upper()}] {alert.title}"[:150]
    fields = [
        {"type": "mrkdwn", "text": f"*Project*\n{alert.project}"},
        {"type": "mrkdwn", "text": f"*Passed / Failed / Flaky*\n{alert.passed} / {alert.failed} / {alert.flaky}"},
    ]
    if alert.branch:
        fields.append({"type": "mrkdwn", "text": f"*Branch*\n`{alert.branch}`"})
    if alert.commit_sha:
        fields.append({"type": "mrkdwn", "text": f"*Commit*\n`{alert.commit_sha[:8]}`"})

    blocks: list[dict[str, Any]] = [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": header_text},
        },
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": alert.summary},
        },
        {
            "type": "section",
            "fields": fields,
        },
    ]

    if alert.top_failures:
        bullet_list = "\n".join(f"• {item}" for item in alert.top_failures[:5])
        blocks.append(
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": f"*Top Failures*\n{bullet_list}"},
            }
        )

    if alert.run_url:
        blocks.append(
            {
                "type": "actions",
                "elements": [
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": "View Test Run"},
                        "url": alert.run_url,
                    }
                ],
            }
        )

    return {
        "text": header_text,
        "attachments": [
            {
                "color": color,
                "blocks": blocks,
            }
        ],
    }


def format_teams_card(alert: TestAlert) -> dict[str, Any]:
    """Render a TestAlert as a Microsoft Teams Adaptive Card webhook message."""
    _, style = _SEVERITY_COLORS.get(alert.severity.lower(), ("#667085", "Default"))
    facts = [
        {"title": "Project", "value": alert.project},
        {"title": "Passed", "value": str(alert.passed)},
        {"title": "Failed", "value": str(alert.failed)},
        {"title": "Flaky", "value": str(alert.flaky)},
    ]
    if alert.branch:
        facts.append({"title": "Branch", "value": alert.branch})
    if alert.commit_sha:
        facts.append({"title": "Commit", "value": alert.commit_sha[:8]})

    body: list[dict[str, Any]] = [
        {
            "type": "TextBlock",
            "text": f"[{alert.severity.upper()}] {alert.title}",
            "weight": "Bolder",
            "size": "Medium",
            "color": style,
            "wrap": True,
        },
        {
            "type": "TextBlock",
            "text": alert.summary,
            "wrap": True,
        },
        {
            "type": "FactSet",
            "facts": facts,
        },
    ]

    if alert.top_failures:
        body.append(
            {
                "type": "TextBlock",
                "text": "Top Failures:\n" + "\n".join(f"- {f}" for f in alert.top_failures[:5]),
                "wrap": True,
            }
        )

    card: dict[str, Any] = {
        "type": "AdaptiveCard",
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "version": "1.4",
        "body": body,
    }
    if alert.run_url:
        card["actions"] = [
            {
                "type": "Action.OpenUrl",
                "title": "View Test Run",
                "url": alert.run_url,
            }
        ]

    return {
        "type": "message",
        "attachments": [
            {
                "contentType": "application/vnd.microsoft.card.adaptive",
                "content": card,
            }
        ],
    }


class ChatAlertAdapter(IntegrationAdapter):
    """Adapter that renders and dispatches alerts to Slack or Microsoft Teams."""

    def __init__(
        self,
        channel: str = "slack",
        webhook_url: str = "",
        transport: Callable[[dict[str, Any]], DeliveryResult] | None = None,
    ) -> None:
        normalized = channel.strip().lower()
        if normalized not in {"slack", "teams"}:
            raise ValueError(f"Unsupported chat channel: {channel!r}")
        super().__init__(
            IntegrationConfig(name=f"chat_alert_{normalized}", endpoint=webhook_url)
        )
        self.channel = normalized
        self._transport = transport

    def build_payload(self, event: dict[str, Any]) -> dict[str, Any]:
        """Build a channel-specific webhook payload from a raw event dictionary."""
        alert = TestAlert(
            title=str(event.get("title", "Test Suite Alert")),
            severity=str(event.get("severity", "warning")),
            project=str(event.get("project", "unknown")),
            summary=str(event.get("summary", "")),
            passed=int(event.get("passed", 0)),
            failed=int(event.get("failed", 0)),
            flaky=int(event.get("flaky", 0)),
            branch=str(event.get("branch", "")),
            commit_sha=str(event.get("commit_sha", "")),
            run_url=str(event.get("run_url", "")),
            top_failures=tuple(str(f) for f in event.get("top_failures", ())),
        )
        return (
            format_slack_blocks(alert)
            if self.channel == "slack"
            else format_teams_card(alert)
        )

    def send_payload(self, payload: dict[str, Any]) -> DeliveryResult:
        """Deliver formatted message via transport or return dry-run payload."""
        if self._transport is not None:
            return self._transport(payload)
        return DeliveryResult(
            adapter=self.name,
            ok=True,
            status_code=200,
            message=f"Formatted {self.channel} alert payload (dry-run).",
            payload=payload,
        )
