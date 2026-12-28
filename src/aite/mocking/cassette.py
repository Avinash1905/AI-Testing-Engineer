"""VCR-style HTTP request/response cassette recorder and replayer."""

from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Mapping

from aite.mocking.http_stub import StubRequest, StubResponse

DEFAULT_REDACTED_HEADERS: frozenset[str] = frozenset(
    {"authorization", "cookie", "set-cookie", "x-api-key", "proxy-authorization"}
)


class RecordMode(str, Enum):
    """Playback strategy controlling when live upstream calls are allowed."""

    NONE = "none"              # Never call live; strictly replay cassette.
    NEW_EPISODES = "new"       # Replay existing matches; record missing ones.
    ALL = "all"                # Always call live and overwrite cassette entries.
    ONCE = "once"              # Record if cassette does not exist, else replay.


class CassetteMissError(LookupError):
    """Raised when no recorded cassette interaction matches an incoming request."""


def redact_headers(
    headers: Mapping[str, str],
    sensitive_keys: frozenset[str] = DEFAULT_REDACTED_HEADERS,
    replacement: str = "<REDACTED>",
) -> dict[str, str]:
    """Return a copy of ``headers`` with sensitive values scrubbed."""
    lower_keys = {k.lower() for k in sensitive_keys}
    return {
        k: (replacement if k.lower() in lower_keys else v)
        for k, v in headers.items()
    }


def fingerprint_request(
    request: StubRequest,
    include_body: bool = True,
    include_query: bool = True,
) -> str:
    """Compute a deterministic SHA-256 fingerprint for matching HTTP requests."""
    canonical: dict[str, Any] = {
        "method": request.method.upper(),
        "path": request.path,
    }
    if include_query:
        canonical["query"] = {k: list(v) for k, v in sorted(request.query.items())}
    if include_body:
        canonical["body_sha256"] = hashlib.sha256(request.body).hexdigest()
    serialized = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class CassetteInteraction:
    """Single recorded request/response pair stored inside a :class:`Cassette`."""

    fingerprint: str
    method: str
    path: str
    query: dict[str, list[str]]
    request_headers: dict[str, str]
    request_body_b64: str
    response_status: int
    response_headers: dict[str, str]
    response_body_b64: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_response(self) -> StubResponse:
        """Decode the stored response payload into a :class:`StubResponse`."""
        raw_body = base64.b64decode(self.response_body_b64.encode("ascii")) if self.response_body_b64 else b""
        return StubResponse(
            status=self.response_status,
            body=raw_body,
            headers=dict(self.response_headers),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "fingerprint": self.fingerprint,
            "request": {
                "method": self.method,
                "path": self.path,
                "query": self.query,
                "headers": self.request_headers,
                "body_b64": self.request_body_b64,
            },
            "response": {
                "status": self.response_status,
                "headers": self.response_headers,
                "body_b64": self.response_body_b64,
            },
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> CassetteInteraction:
        req = data["request"]
        resp = data["response"]
        return cls(
            fingerprint=str(data["fingerprint"]),
            method=str(req["method"]),
            path=str(req["path"]),
            query={str(k): [str(x) for x in v] for k, v in dict(req.get("query", {})).items()},
            request_headers={str(k): str(v) for k, v in dict(req.get("headers", {})).items()},
            request_body_b64=str(req.get("body_b64", "")),
            response_status=int(resp["status"]),
            response_headers={str(k): str(v) for k, v in dict(resp.get("headers", {})).items()},
            response_body_b64=str(resp.get("body_b64", "")),
            metadata=dict(data.get("metadata", {})),
        )


class Cassette:
    """In-memory collection of recorded HTTP interactions with JSON persistence."""

    def __init__(
        self,
        name: str,
        interactions: list[CassetteInteraction] | None = None,
        redacted_headers: frozenset[str] = DEFAULT_REDACTED_HEADERS,
    ) -> None:
        self.name = name
        self._interactions: list[CassetteInteraction] = list(interactions or [])
        self._redacted_headers = redacted_headers
        self._replay_cursor: dict[str, int] = {}

    @property
    def interactions(self) -> tuple[CassetteInteraction, ...]:
        return tuple(self._interactions)

    def __len__(self) -> int:
        return len(self._interactions)

    def record(
        self,
        request: StubRequest,
        response: StubResponse,
        include_body: bool = True,
        include_query: bool = True,
    ) -> CassetteInteraction:
        """Store a request/response interaction with sensitive headers redacted."""
        fp = fingerprint_request(request, include_body=include_body, include_query=include_query)
        interaction = CassetteInteraction(
            fingerprint=fp,
            method=request.method.upper(),
            path=request.path,
            query={k: list(v) for k, v in request.query.items()},
            request_headers=redact_headers(request.headers, self._redacted_headers),
            request_body_b64=base64.b64encode(request.body).decode("ascii") if request.body else "",
            response_status=response.status,
            response_headers=redact_headers(response.headers, self._redacted_headers),
            response_body_b64=base64.b64encode(response.body).decode("ascii") if response.body else "",
        )
        self._interactions.append(interaction)
        return interaction

    def find_next(self, fingerprint: str) -> CassetteInteraction | None:
        """Return the next sequential interaction matching ``fingerprint``."""
        matches = [i for i in self._interactions if i.fingerprint == fingerprint]
        if not matches:
            return None
        cursor = self._replay_cursor.get(fingerprint, 0)
        idx = min(cursor, len(matches) - 1)
        self._replay_cursor[fingerprint] = cursor + 1
        return matches[idx]

    def reset_cursors(self) -> None:
        """Rewind replay cursors for all fingerprints."""
        self._replay_cursor.clear()

    def clear(self) -> None:
        """Discard all recorded interactions and cursors."""
        self._interactions.clear()
        self._replay_cursor.clear()

    def save(self, path: Path) -> None:
        """Persist cassette to a sorted JSON file."""
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "name": self.name,
            "interactions": [item.to_dict() for item in self._interactions],
        }
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    @classmethod
    def load(
        cls,
        path: Path,
        redacted_headers: frozenset[str] = DEFAULT_REDACTED_HEADERS,
    ) -> Cassette:
        """Load a cassette from disk; raise FileNotFoundError if absent."""
        raw = json.loads(path.read_text(encoding="utf-8"))
        items = [CassetteInteraction.from_dict(item) for item in raw.get("interactions", [])]
        return cls(
            name=str(raw.get("name", path.stem)),
            interactions=items,
            redacted_headers=redacted_headers,
        )


class CassettePlayer:
    """Executes requests against a :class:`Cassette` according to :class:`RecordMode`."""

    def __init__(
        self,
        path: Path,
        mode: RecordMode = RecordMode.NONE,
        transport: Callable[[StubRequest], StubResponse] | None = None,
        include_body: bool = True,
        include_query: bool = True,
    ) -> None:
        self._path = path
        self._mode = mode
        self._transport = transport
        self._include_body = include_body
        self._include_query = include_query
        self._existed = path.exists()
        self._dirty = False

        if self._mode == RecordMode.ALL or not self._existed:
            self._cassette = Cassette(name=path.stem)
        else:
            self._cassette = Cassette.load(path)

    @property
    def cassette(self) -> Cassette:
        return self._cassette

    def handle(self, request: StubRequest) -> StubResponse:
        """Serve ``request`` from cassette or record via ``transport`` per mode."""
        fp = fingerprint_request(
            request,
            include_body=self._include_body,
            include_query=self._include_query,
        )
        can_replay = self._mode != RecordMode.ALL
        if can_replay:
            matched = self._cassette.find_next(fp)
            if matched is not None:
                return matched.to_response()

        allow_record = (
            self._mode == RecordMode.ALL
            or self._mode == RecordMode.NEW_EPISODES
            or (self._mode == RecordMode.ONCE and not self._existed)
        )
        if not allow_record or self._transport is None:
            raise CassetteMissError(
                f"No cassette entry for {request.method} {request.path} in {self._path.name}"
            )

        response = self._transport(request)
        self._cassette.record(
            request,
            response,
            include_body=self._include_body,
            include_query=self._include_query,
        )
        self._dirty = True
        return response

    def flush(self) -> None:
        """Write cassette changes back to disk if new interactions were recorded."""
        if self._dirty:
            self._cassette.save(self._path)
            self._dirty = False

    def __enter__(self) -> CassettePlayer:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.flush()
