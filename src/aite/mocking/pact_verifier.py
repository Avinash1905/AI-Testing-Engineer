"""Consumer/provider contract (Pact) schema and verification engine."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

from aite.mocking.http_stub import StubRequest, StubResponse


def _match_rule(expected: Any, actual: Any, path: str, errors: list[str]) -> None:
    """Recursively verify ``actual`` against an expected literal or matcher spec."""
    if isinstance(expected, Mapping) and "__matcher__" in expected:
        matcher = expected["__matcher__"]
        if matcher == "type":
            expected_type = expected.get("type")
            type_map: dict[str, type[Any] | tuple[type[Any], ...]] = {
                "str": str,
                "int": int,
                "float": (int, float),
                "bool": bool,
                "list": list,
                "dict": dict,
                "null": type(None),
            }
            target_t = type_map.get(str(expected_type))
            if target_t is None or not isinstance(actual, target_t) or (
                expected_type == "int" and isinstance(actual, bool)
            ):
                errors.append(f"{path}: expected type {expected_type}, got {type(actual).__name__}")
            return
        if matcher == "regex":
            pattern = str(expected["pattern"])
            if not isinstance(actual, str) or re.search(pattern, actual) is None:
                errors.append(f"{path}: value {actual!r} did not match regex {pattern!r}")
            return
        if matcher == "each_like":
            if not isinstance(actual, list):
                errors.append(f"{path}: expected list, got {type(actual).__name__}")
                return
            min_len = int(expected.get("min", 1))
            if len(actual) < min_len:
                errors.append(f"{path}: expected >= {min_len} items, got {len(actual)}")
            template = expected["template"]
            for idx, item in enumerate(actual):
                _match_rule(template, item, f"{path}[{idx}]", errors)
            return

    if isinstance(expected, Mapping):
        if not isinstance(actual, Mapping):
            errors.append(f"{path}: expected object, got {type(actual).__name__}")
            return
        for key, sub_expected in expected.items():
            if key not in actual:
                errors.append(f"{path}.{key}: missing required field")
            else:
                _match_rule(sub_expected, actual[key], f"{path}.{key}", errors)
        return

    if isinstance(expected, list):
        if not isinstance(actual, list):
            errors.append(f"{path}: expected list, got {type(actual).__name__}")
            return
        if len(expected) != len(actual):
            errors.append(f"{path}: expected length {len(expected)}, got {len(actual)}")
            return
        for idx, (exp_item, act_item) in enumerate(zip(expected, actual)):
            _match_rule(exp_item, act_item, f"{path}[{idx}]", errors)
        return

    if expected != actual:
        errors.append(f"{path}: expected {expected!r}, got {actual!r}")


def like_type(type_name: str) -> dict[str, Any]:
    """Build a type matcher spec (e.g. ``'str'``, ``'int'``, ``'bool'``)."""
    return {"__matcher__": "type", "type": type_name}


def like_regex(pattern: str) -> dict[str, Any]:
    """Build a regex matcher spec for contract assertions."""
    return {"__matcher__": "regex", "pattern": pattern}


def each_like(template: Any, min_items: int = 1) -> dict[str, Any]:
    """Build an array-element matcher requiring at least ``min_items`` entries."""
    return {"__matcher__": "each_like", "template": template, "min": min_items}


@dataclass(frozen=True, slots=True)
class PactRequest:
    """Consumer request contract sent to a provider during verification."""

    method: str
    path: str
    query: Mapping[str, str] = field(default_factory=dict)
    headers: Mapping[str, str] = field(default_factory=dict)
    body: Any = None

    def to_stub_request(self) -> StubRequest:
        encoded = json.dumps(self.body).encode("utf-8") if self.body is not None else b""
        query_map = {k: (v,) for k, v in self.query.items()}
        return StubRequest(
            method=self.method.upper(),
            path=self.path,
            query=query_map,
            headers=dict(self.headers),
            body=encoded,
        )


@dataclass(frozen=True, slots=True)
class PactResponse:
    """Expected provider response constraints."""

    status: int
    headers: Mapping[str, Any] = field(default_factory=dict)
    body: Any = None


@dataclass(frozen=True, slots=True)
class PactInteraction:
    """Single consumer expectation against a provider."""

    description: str
    request: PactRequest
    response: PactResponse
    provider_state: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "description": self.description,
            "provider_state": self.provider_state,
            "request": {
                "method": self.request.method,
                "path": self.request.path,
                "query": dict(self.request.query),
                "headers": dict(self.request.headers),
                "body": self.request.body,
            },
            "response": {
                "status": self.response.status,
                "headers": dict(self.response.headers),
                "body": self.response.body,
            },
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> PactInteraction:
        req = data["request"]
        resp = data["response"]
        return cls(
            description=str(data["description"]),
            provider_state=str(data["provider_state"]) if data.get("provider_state") is not None else None,
            request=PactRequest(
                method=str(req["method"]),
                path=str(req["path"]),
                query={str(k): str(v) for k, v in dict(req.get("query", {})).items()},
                headers={str(k): str(v) for k, v in dict(req.get("headers", {})).items()},
                body=req.get("body"),
            ),
            response=PactResponse(
                status=int(resp["status"]),
                headers=dict(resp.get("headers", {})),
                body=resp.get("body"),
            ),
        )


@dataclass(frozen=True, slots=True)
class PactContract:
    """Serializable contract defining interactions between consumer and provider."""

    consumer: str
    provider: str
    interactions: tuple[PactInteraction, ...]
    version: str = "1.0.0"

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": self.version,
            "consumer": self.consumer,
            "provider": self.provider,
            "interactions": [item.to_dict() for item in self.interactions],
        }
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> PactContract:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return cls(
            consumer=str(raw["consumer"]),
            provider=str(raw["provider"]),
            version=str(raw.get("version", "1.0.0")),
            interactions=tuple(PactInteraction.from_dict(i) for i in raw.get("interactions", [])),
        )


@dataclass(frozen=True, slots=True)
class InteractionVerification:
    """Outcome of verifying a single :class:`PactInteraction`."""

    description: str
    passed: bool
    mismatches: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PactVerificationReport:
    """Aggregated verification result for an entire :class:`PactContract`."""

    consumer: str
    provider: str
    results: tuple[InteractionVerification, ...]

    @property
    def passed(self) -> bool:
        return all(r.passed for r in self.results)

    @property
    def failed_count(self) -> int:
        return sum(1 for r in self.results if not r.passed)


class PactVerifier:
    """Executes contract interactions against a provider handler and verifies responses."""

    def __init__(
        self,
        provider_handler: Callable[[StubRequest], StubResponse],
        state_handlers: Mapping[str, Callable[[], None]] | None = None,
    ) -> None:
        self._handler = provider_handler
        self._state_handlers = dict(state_handlers or {})

    def verify_interaction(self, interaction: PactInteraction) -> InteractionVerification:
        """Verify one interaction against the provider handler."""
        mismatches: list[str] = []
        if interaction.provider_state is not None:
            setup = self._state_handlers.get(interaction.provider_state)
            if setup is None:
                return InteractionVerification(
                    description=interaction.description,
                    passed=False,
                    mismatches=(f"Missing provider state handler: {interaction.provider_state!r}",),
                )
            setup()

        actual_resp = self._handler(interaction.request.to_stub_request())
        if actual_resp.status != interaction.response.status:
            mismatches.append(
                f"status: expected {interaction.response.status}, got {actual_resp.status}"
            )

        for key, exp_val in interaction.response.headers.items():
            act_val = None
            for h_key, h_val in actual_resp.headers.items():
                if h_key.lower() == key.lower():
                    act_val = h_val
                    break
            if act_val is None:
                mismatches.append(f"headers.{key}: missing header")
            else:
                _match_rule(exp_val, act_val, f"headers.{key}", mismatches)

        if interaction.response.body is not None:
            try:
                parsed_body = json.loads(actual_resp.body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                mismatches.append(f"body: invalid JSON ({exc})")
            else:
                _match_rule(interaction.response.body, parsed_body, "body", mismatches)

        return InteractionVerification(
            description=interaction.description,
            passed=not mismatches,
            mismatches=tuple(mismatches),
        )

    def verify(self, contract: PactContract) -> PactVerificationReport:
        """Verify every interaction in ``contract`` and return a full report."""
        results = tuple(self.verify_interaction(item) for item in contract.interactions)
        return PactVerificationReport(
            consumer=contract.consumer,
            provider=contract.provider,
            results=results,
        )
