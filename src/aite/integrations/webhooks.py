"""HMAC-SHA256 signed webhook verification and event dispatching."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import hmac
import json
import time
from typing import Any, Callable, Mapping

WebhookHandler = Callable[["WebhookEvent"], Any]


class WebhookVerificationError(ValueError):
    """Raised when a webhook signature, timestamp, or payload fails validation."""


@dataclass(frozen=True, slots=True)
class WebhookEvent:
    """Verified webhook event delivered to registered handlers."""

    event_id: str
    event_type: str
    payload: dict[str, Any]
    received_at: float = field(default_factory=time.time)
    headers: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class DispatchSummary:
    """Summary of handler execution results for a verified webhook."""

    event_id: str
    event_type: str
    handlers_invoked: int
    results: tuple[Any, ...]
    errors: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.errors


def compute_signature(
    secret: str | bytes,
    body: bytes,
    timestamp: str | int | None = None,
    prefix: str = "sha256=",
) -> str:
    """Compute an HMAC-SHA256 signature over optional `<ts>.<body>` bytes."""
    key = secret.encode("utf-8") if isinstance(secret, str) else secret
    signed_bytes = (
        f"{timestamp}.".encode("utf-8") + body if timestamp is not None else body
    )
    digest = hmac.new(key, signed_bytes, hashlib.sha256).hexdigest()
    return f"{prefix}{digest}"


def verify_signature(
    secret: str | bytes,
    body: bytes,
    signature_header: str,
    timestamp_header: str | None = None,
    tolerance_seconds: int = 300,
    now: float | None = None,
) -> bool:
    """Verify HMAC-SHA256 signature in constant time with optional replay window."""
    if not signature_header:
        raise WebhookVerificationError("Missing webhook signature header.")

    ts_value: str | None = None
    if timestamp_header is not None and timestamp_header.strip():
        ts_value = timestamp_header.strip()
        try:
            ts_int = int(ts_value)
        except ValueError as exc:
            raise WebhookVerificationError(
                f"Invalid webhook timestamp header: {ts_value!r}"
            ) from exc
        current = time.time() if now is None else now
        if tolerance_seconds > 0 and abs(current - ts_int) > tolerance_seconds:
            raise WebhookVerificationError(
                "Webhook timestamp outside allowed replay tolerance window."
            )

    expected = compute_signature(secret, body, timestamp=ts_value)
    candidate = signature_header.strip()
    if "=" not in candidate:
        candidate = f"sha256={candidate}"

    if not hmac.compare_digest(expected.lower(), candidate.lower()):
        raise WebhookVerificationError("Invalid webhook HMAC signature.")
    return True


class WebhookDispatcher:
    """Verifies incoming webhook payloads, deduplicates replays, and routes events."""

    def __init__(
        self,
        secret: str | bytes,
        tolerance_seconds: int = 300,
        max_seen_ids: int = 1000,
    ) -> None:
        self._secret = secret
        self.tolerance_seconds = tolerance_seconds
        self.max_seen_ids = max(10, max_seen_ids)
        self._handlers: dict[str, list[WebhookHandler]] = {}
        self._seen_order: list[str] = []
        self._seen_set: set[str] = set()

    def register(self, event_type: str, handler: WebhookHandler) -> None:
        """Subscribe `handler` to an exact event type or wildcard `*`."""
        self._handlers.setdefault(event_type, []).append(handler)

    def handle_request(
        self,
        body: bytes,
        headers: Mapping[str, str],
        now: float | None = None,
    ) -> DispatchSummary:
        """Verify headers/signature, parse JSON payload, and invoke matching handlers."""
        norm_headers = {k.lower(): v for k, v in headers.items()}
        signature = (
            norm_headers.get("x-aite-signature")
            or norm_headers.get("x-hub-signature-256")
            or ""
        )
        timestamp = norm_headers.get("x-aite-timestamp")
        verify_signature(
            secret=self._secret,
            body=body,
            signature_header=signature,
            timestamp_header=timestamp,
            tolerance_seconds=self.tolerance_seconds,
            now=now,
        )

        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise WebhookVerificationError(f"Malformed JSON webhook body: {exc}") from exc
        if not isinstance(payload, dict):
            raise WebhookVerificationError("Webhook JSON payload must be an object.")

        event_type = (
            norm_headers.get("x-aite-event")
            or norm_headers.get("x-github-event")
            or str(payload.get("event_type", "unknown"))
        )
        event_id = (
            norm_headers.get("x-aite-delivery")
            or norm_headers.get("x-github-delivery")
            or str(payload.get("event_id") or hashlib.sha256(body).hexdigest()[:16])
        )

        if event_id in self._seen_set:
            return DispatchSummary(
                event_id=event_id,
                event_type=event_type,
                handlers_invoked=0,
                results=(),
                errors=(),
            )
        self._remember_id(event_id)

        event = WebhookEvent(
            event_id=event_id,
            event_type=event_type,
            payload=payload,
            received_at=time.time() if now is None else now,
            headers=dict(norm_headers),
        )
        return self._dispatch(event)

    def _dispatch(self, event: WebhookEvent) -> DispatchSummary:
        matched = list(self._handlers.get(event.event_type, ()))
        if event.event_type != "*":
            matched.extend(self._handlers.get("*", ()))

        results: list[Any] = []
        errors: list[str] = []
        for handler in matched:
            try:
                results.append(handler(event))
            except Exception as exc:
                errors.append(f"{getattr(handler, '__name__', 'handler')}: {exc}")

        return DispatchSummary(
            event_id=event.event_id,
            event_type=event.event_type,
            handlers_invoked=len(matched),
            results=tuple(results),
            errors=tuple(errors),
        )

    def _remember_id(self, event_id: str) -> None:
        self._seen_order.append(event_id)
        self._seen_set.add(event_id)
        while len(self._seen_order) > self.max_seen_ids:
            oldest = self._seen_order.pop(0)
            self._seen_set.discard(oldest)
