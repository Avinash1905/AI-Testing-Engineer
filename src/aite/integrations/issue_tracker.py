"""Jira and Linear bug payload builders with deduplication fingerprints."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
from typing import Any

_JIRA_PRIORITY = {
    "critical": "Highest",
    "high": "High",
    "medium": "Medium",
    "low": "Low",
}

_LINEAR_PRIORITY = {
    "critical": 1,  # Urgent
    "high": 2,
    "medium": 3,
    "low": 4,
}


@dataclass(frozen=True, slots=True)
class BugReport:
    """Canonical bug report generated from a test failure cluster."""

    title: str
    severity: str
    summary: str
    test_ids: tuple[str, ...]
    exception_type: str = ""
    signature: str = ""
    suspect_commit: str = ""
    suspect_files: tuple[str, ...] = ()
    reproduction_steps: tuple[str, ...] = ()
    labels: tuple[str, ...] = ("automated-test", "aite")
    metadata: dict[str, str] = field(default_factory=dict)

    @property
    def fingerprint(self) -> str:
        """Stable deduplication key for preventing duplicate bug tickets."""
        return compute_issue_fingerprint(
            exception_type=self.exception_type,
            signature=self.signature,
            test_ids=self.test_ids,
        )


def compute_issue_fingerprint(
    exception_type: str,
    signature: str,
    test_ids: tuple[str, ...],
) -> str:
    """Compute a short SHA-256 fingerprint for issue deduplication."""
    raw = "|".join([exception_type, signature, *sorted(test_ids)[:5]])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def _adf_paragraph(text: str) -> dict[str, Any]:
    return {
        "type": "paragraph",
        "content": [{"type": "text", "text": text}],
    }


def _adf_heading(text: str, level: int = 3) -> dict[str, Any]:
    return {
        "type": "heading",
        "attrs": {"level": level},
        "content": [{"type": "text", "text": text}],
    }


def _adf_bullet_list(items: tuple[str, ...] | list[str]) -> dict[str, Any]:
    return {
        "type": "bulletList",
        "content": [
            {
                "type": "listItem",
                "content": [_adf_paragraph(item)],
            }
            for item in items
        ],
    }


def build_jira_issue_payload(
    report: BugReport,
    project_key: str,
    issue_type: str = "Bug",
    component: str | None = None,
) -> dict[str, Any]:
    """Build a Jira REST API v3 issue creation payload with ADF description."""
    content: list[dict[str, Any]] = [
        _adf_paragraph(report.summary),
        _adf_heading("Failure Details"),
        _adf_bullet_list(
            [
                f"Fingerprint: {report.fingerprint}",
                f"Exception: {report.exception_type or 'Unknown'}",
                f"Suspect commit: {report.suspect_commit or 'Unattributed'}",
            ]
        ),
    ]
    if report.test_ids:
        content.append(_adf_heading("Affected Tests"))
        content.append(_adf_bullet_list(report.test_ids[:15]))
    if report.suspect_files:
        content.append(_adf_heading("Suspect Files"))
        content.append(_adf_bullet_list(report.suspect_files[:10]))
    if report.reproduction_steps:
        content.append(_adf_heading("Reproduction Steps"))
        content.append(_adf_bullet_list(report.reproduction_steps))

    labels = sorted({*report.labels, f"aite-fp-{report.fingerprint}"})
    fields: dict[str, Any] = {
        "project": {"key": project_key},
        "summary": report.title[:255],
        "issuetype": {"name": issue_type},
        "priority": {"name": _JIRA_PRIORITY.get(report.severity.lower(), "Medium")},
        "labels": labels,
        "description": {
            "type": "doc",
            "version": 1,
            "content": content,
        },
    }
    if component:
        fields["components"] = [{"name": component}]
    return {"fields": fields}


def build_linear_issue_payload(
    report: BugReport,
    team_id: str,
    label_ids: tuple[str, ...] = (),
    state_id: str | None = None,
) -> dict[str, Any]:
    """Build a Linear GraphQL `issueCreate` mutation request dictionary."""
    lines = [
        report.summary,
        "",
        "### Failure Details",
        f"- **Fingerprint:** `{report.fingerprint}`",
        f"- **Exception:** `{report.exception_type or 'Unknown'}`",
        f"- **Suspect Commit:** `{report.suspect_commit or 'Unattributed'}`",
    ]
    if report.test_ids:
        lines.extend(["", "### Affected Tests"])
        lines.extend(f"- `{tid}`" for tid in report.test_ids[:15])
    if report.suspect_files:
        lines.extend(["", "### Suspect Files"])
        lines.extend(f"- `{path}`" for path in report.suspect_files[:10])
    if report.reproduction_steps:
        lines.extend(["", "### Reproduction Steps"])
        lines.extend(
            f"{idx}. {step}" for idx, step in enumerate(report.reproduction_steps, start=1)
        )

    variables_input: dict[str, Any] = {
        "teamId": team_id,
        "title": report.title[:255],
        "description": "\n".join(lines),
        "priority": _LINEAR_PRIORITY.get(report.severity.lower(), 3),
    }
    if label_ids:
        variables_input["labelIds"] = list(label_ids)
    if state_id:
        variables_input["stateId"] = state_id

    mutation = (
        "mutation CreateTestBug($input: IssueCreateInput!) { "
        "issueCreate(input: $input) { success issue { id identifier url } } "
        "}"
    )
    return {
        "query": mutation,
        "variables": {"input": variables_input},
        "fingerprint": report.fingerprint,
    }
