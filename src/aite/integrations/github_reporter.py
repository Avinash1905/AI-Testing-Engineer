"""GitHub Pull Request check-run payload builder and reporter adapter."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

from aite.integrations.base import DeliveryResult, IntegrationAdapter, IntegrationConfig

_MAX_ANNOTATIONS_PER_REQUEST = 50
_LEVEL_MAP = {
    "error": "failure",
    "failed": "failure",
    "critical": "failure",
    "high": "failure",
    "warning": "warning",
    "medium": "warning",
    "notice": "notice",
    "low": "notice",
}


@dataclass(frozen=True, slots=True)
class CheckAnnotation:
    """Single GitHub Check Run inline annotation."""

    path: str
    start_line: int
    end_line: int
    level: str  # notice | warning | failure
    title: str
    message: str
    raw_details: str = ""

    def to_api_dict(self) -> dict[str, Any]:
        """Serialize annotation into GitHub Checks API JSON schema."""
        payload: dict[str, Any] = {
            "path": self.path.replace("\\", "/"),
            "start_line": max(1, self.start_line),
            "end_line": max(max(1, self.start_line), self.end_line),
            "annotation_level": _LEVEL_MAP.get(self.level.lower(), "warning"),
            "title": self.title[:255],
            "message": self.message[:65535],
        }
        if self.raw_details:
            payload["raw_details"] = self.raw_details[:65535]
        return payload


@dataclass(frozen=True, slots=True)
class CheckRunPayload:
    """Structured representation of a GitHub Check Run submission."""

    name: str
    head_sha: str
    conclusion: str  # success | failure | neutral | cancelled | action_required
    title: str
    summary: str
    text: str = ""
    annotations: tuple[CheckAnnotation, ...] = ()
    external_id: str = ""
    details_url: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def to_batches(self) -> list[dict[str, Any]]:
        """Split payload into API requests respecting GitHub's 50-annotation cap."""
        base_output: dict[str, Any] = {
            "title": self.title[:255],
            "summary": self.summary[:65535],
        }
        if self.text:
            base_output["text"] = self.text[:65535]

        annotation_dicts = [ann.to_api_dict() for ann in self.annotations]
        if not annotation_dicts:
            request: dict[str, Any] = {
                "name": self.name,
                "head_sha": self.head_sha,
                "status": "completed",
                "conclusion": self.conclusion,
                "output": base_output,
            }
            if self.external_id:
                request["external_id"] = self.external_id
            if self.details_url:
                request["details_url"] = self.details_url
            return [request]

        batches: list[dict[str, Any]] = []
        for start in range(0, len(annotation_dicts), _MAX_ANNOTATIONS_PER_REQUEST):
            chunk = annotation_dicts[start : start + _MAX_ANNOTATIONS_PER_REQUEST]
            output = dict(base_output)
            output["annotations"] = chunk
            request = {
                "name": self.name,
                "head_sha": self.head_sha,
                "status": "completed",
                "conclusion": self.conclusion,
                "output": output,
            }
            if self.external_id:
                request["external_id"] = self.external_id
            if self.details_url:
                request["details_url"] = self.details_url
            batches.append(request)
        return batches


class GitHubCheckReporter(IntegrationAdapter):
    """Formats and delivers `aite` test results as GitHub PR check runs."""

    def __init__(
        self,
        repository: str,
        check_name: str = "aite / test-intelligence",
        transport: Callable[[dict[str, Any]], DeliveryResult] | None = None,
        config: IntegrationConfig | None = None,
    ) -> None:
        super().__init__(
            config
            or IntegrationConfig(
                name="github_checks",
                endpoint=f"https://api.github.com/repos/{repository}/check-runs",
            )
        )
        self.repository = repository
        self.check_name = check_name
        self._transport = transport

    def build_check_run(
        self,
        head_sha: str,
        passed: int,
        failed: int,
        skipped: int = 0,
        annotations: Sequence[CheckAnnotation] = (),
        coverage_pct: float | None = None,
        details_url: str = "",
        run_id: str = "",
    ) -> CheckRunPayload:
        """Create a complete CheckRunPayload summarizing test execution."""
        conclusion = "success" if failed == 0 else "failure"
        total = passed + failed + skipped
        title = (
            f"All {passed} test(s) passed"
            if failed == 0
            else f"{failed} of {total} test(s) failed"
        )
        lines = [
            f"### {self.check_name}",
            "",
            "| Metric | Value |",
            "| --- | ---: |",
            f"| Passed | {passed} |",
            f"| Failed | {failed} |",
            f"| Skipped | {skipped} |",
        ]
        if coverage_pct is not None:
            lines.append(f"| Coverage | {coverage_pct:.1f}% |")
        if annotations:
            lines.extend(["", f"Attached **{len(annotations)}** inline annotation(s)."])

        return CheckRunPayload(
            name=self.check_name,
            head_sha=head_sha,
            conclusion=conclusion,
            title=title,
            summary="\n".join(lines),
            annotations=tuple(annotations),
            external_id=run_id,
            details_url=details_url,
        )

    def build_payload(self, event: dict[str, Any]) -> dict[str, Any]:
        """Convert a generic test-run event dictionary into batched check-run requests."""
        raw_annotations = event.get("annotations", ())
        annotations = [
            CheckAnnotation(
                path=str(item["path"]),
                start_line=int(item.get("line", item.get("start_line", 1))),
                end_line=int(item.get("end_line", item.get("line", 1))),
                level=str(item.get("level", "failure")),
                title=str(item.get("title", "Test failure")),
                message=str(item.get("message", "")),
                raw_details=str(item.get("raw_details", "")),
            )
            for item in raw_annotations
        ]
        check_run = self.build_check_run(
            head_sha=str(event["head_sha"]),
            passed=int(event.get("passed", 0)),
            failed=int(event.get("failed", 0)),
            skipped=int(event.get("skipped", 0)),
            annotations=annotations,
            coverage_pct=event.get("coverage_pct"),
            details_url=str(event.get("details_url", "")),
            run_id=str(event.get("run_id", "")),
        )
        batches = check_run.to_batches()
        return {
            "repository": self.repository,
            "endpoint": self.config.endpoint,
            "batches": batches,
            "batch_count": len(batches),
        }

    def send_payload(self, payload: dict[str, Any]) -> DeliveryResult:
        """Deliver prepared payload via injected transport or dry-run return."""
        if self._transport is not None:
            return self._transport(payload)
        return DeliveryResult(
            adapter=self.name,
            ok=True,
            status_code=201,
            message=f"Prepared {payload.get('batch_count', 1)} check-run batch(es) (dry-run).",
            payload=payload,
        )
