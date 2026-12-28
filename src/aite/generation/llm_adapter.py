"""Provider-agnostic LLM adapter with caching, retries, and deterministic fallback."""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Protocol

_CODE_FENCE_RE = re.compile(r"```(?:json|python)?\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class LLMRequest:
    """Normalized prompt request dispatched to a language model backend."""

    system: str
    user: str
    temperature: float = 0.0
    max_tokens: int = 1024
    model: str = "default"
    metadata: Mapping[str, str] = field(default_factory=dict)

    def cache_key(self) -> str:
        payload = json.dumps(
            {
                "system": self.system,
                "user": self.user,
                "temperature": self.temperature,
                "max_tokens": self.max_tokens,
                "model": self.model,
            },
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


@dataclass(frozen=True, slots=True)
class LLMResponse:
    """Normalized completion returned by a provider or fallback engine."""

    text: str
    model: str
    provider: str
    used_fallback: bool = False
    cached: bool = False
    attempts: int = 1
    latency_ms: float = 0.0


class LLMProvider(Protocol):
    """Minimal protocol implemented by concrete LLM backends."""

    name: str

    def complete(self, request: LLMRequest) -> str:
        """Return completion text for ``request`` or raise on failure."""


class DeterministicFallbackProvider:
    """Offline rule-based fallback returning repeatable test templates."""

    name = "deterministic_fallback"

    def __init__(self, templates: Mapping[str, str] | None = None) -> None:
        self._templates = dict(templates or {})

    def complete(self, request: LLMRequest) -> str:
        task = request.metadata.get("task", "unit_tests")
        if task in self._templates:
            return self._templates[task]
        lowered = request.user.lower()
        if "json" in lowered:
            digest = request.cache_key()[:8]
            return json.dumps(
                {
                    "mode": "deterministic_fallback",
                    "request_id": digest,
                    "cases": [
                        {"label": "null_input", "kind": "null"},
                        {"label": "empty_input", "kind": "empty"},
                        {"label": "boundary_input", "kind": "boundary"},
                    ],
                },
                indent=2,
            )
        target = request.metadata.get("target", "target_fn")
        safe_name = self._safe_name(target)
        return (
            f'"""Deterministic fallback contract test for {target}."""\n\n'
            f"def test_{safe_name}_fallback_contract(subject: object) -> None:\n"
            f"    assert callable(subject), 'Expected callable target for {target}'\n"
            f"    assert hasattr(subject, '__name__')\n"
        )

    @staticmethod
    def _safe_name(raw: str) -> str:
        return re.sub(r"[^a-zA-Z0-9_]+", "_", raw).strip("_").lower() or "target"


class CallableProvider:
    """Adapts a simple ``(LLMRequest) -> str`` function into an ``LLMProvider``."""

    def __init__(self, name: str, fn: Callable[[LLMRequest], str]) -> None:
        self.name = name
        self._fn = fn

    def complete(self, request: LLMRequest) -> str:
        return self._fn(request)


class LLMAdapter:
    """Orchestrates primary LLM invocation, caching, retries, and fallback."""

    def __init__(
        self,
        primary: LLMProvider | None = None,
        fallback: LLMProvider | None = None,
        *,
        max_retries: int = 2,
        enable_cache: bool = True,
        sleep_fn: Callable[[float], None] = time.sleep,
        backoff_base: float = 0.0,
    ) -> None:
        self.primary = primary
        self.fallback: LLMProvider = fallback or DeterministicFallbackProvider()
        self.max_retries = max(0, max_retries)
        self.enable_cache = enable_cache
        self._sleep_fn = sleep_fn
        self._backoff_base = max(0.0, backoff_base)
        self._cache: dict[str, LLMResponse] = {}
        self.history: list[tuple[str, str, bool]] = []

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Execute ``request``, falling back cleanly when primary is missing or fails."""
        key = request.cache_key()
        if self.enable_cache and key in self._cache:
            cached = self._cache[key]
            return LLMResponse(
                text=cached.text,
                model=cached.model,
                provider=cached.provider,
                used_fallback=cached.used_fallback,
                cached=True,
                attempts=0,
                latency_ms=0.0,
            )

        attempts = 0
        start = time.perf_counter()
        if self.primary is not None:
            for attempt in range(self.max_retries + 1):
                attempts = attempt + 1
                try:
                    text = self.primary.complete(request)
                    if not isinstance(text, str) or not text.strip():
                        raise ValueError("Provider returned empty completion")
                    elapsed = round((time.perf_counter() - start) * 1000.0, 3)
                    resp = LLMResponse(
                        text=text,
                        model=request.model,
                        provider=self.primary.name,
                        used_fallback=False,
                        attempts=attempts,
                        latency_ms=elapsed,
                    )
                    self._record(key, resp)
                    return resp
                except Exception:  # noqa: BLE001
                    if attempt < self.max_retries and self._backoff_base > 0:
                        self._sleep_fn(self._backoff_base * (2**attempt))

        text = self.fallback.complete(request)
        elapsed = round((time.perf_counter() - start) * 1000.0, 3)
        resp = LLMResponse(
            text=text,
            model=request.model,
            provider=self.fallback.name,
            used_fallback=True,
            attempts=max(1, attempts),
            latency_ms=elapsed,
        )
        self._record(key, resp)
        return resp

    def clear_cache(self) -> None:
        self._cache.clear()

    @staticmethod
    def extract_json(text: str) -> Any:
        """Extract and parse a JSON payload from raw or markdown-fenced text."""
        stripped = text.strip()
        try:
            return json.loads(stripped)
        except json.JSONDecodeError:
            pass
        match = _CODE_FENCE_RE.search(stripped)
        if match:
            return json.loads(match.group(1).strip())
        first_brace = min((i for i in (stripped.find("{"), stripped.find("[")) if i >= 0), default=-1)
        if first_brace >= 0:
            return json.loads(stripped[first_brace:])
        raise ValueError("No valid JSON payload found in LLM response")

    @staticmethod
    def extract_code(text: str) -> str:
        """Extract Python code from markdown fences or return stripped text."""
        match = _CODE_FENCE_RE.search(text)
        return match.group(1).strip() if match else text.strip()

    def _record(self, key: str, resp: LLMResponse) -> None:
        if self.enable_cache:
            self._cache[key] = resp
        self.history.append((key, resp.provider, resp.used_fallback))
