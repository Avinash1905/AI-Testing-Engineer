"""Versioned prompt registry and budget-aware context packer."""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field
from typing import Mapping, Sequence

_PLACEHOLDER_RE = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")


def estimate_tokens(text: str, chars_per_token: float = 4.0) -> int:
    """Estimate token count for a text snippet using a conservative ratio."""
    if not text:
        return 0
    if chars_per_token <= 0:
        raise ValueError("chars_per_token must be positive")
    return max(1, math.ceil(len(text) / chars_per_token))


@dataclass(frozen=True, slots=True)
class PromptTemplate:
    """Reusable, versioned prompt template with explicit placeholder checks."""

    name: str
    version: str
    system: str
    user: str
    description: str = ""
    tags: tuple[str, ...] = ()

    @property
    def placeholders(self) -> frozenset[str]:
        """Return all named placeholders referenced in system and user text."""
        found = set(_PLACEHOLDER_RE.findall(self.system))
        found.update(_PLACEHOLDER_RE.findall(self.user))
        return frozenset(found)

    def render(self, variables: Mapping[str, str], *, strict: bool = True) -> tuple[str, str]:
        """Render the template into a ``(system, user)`` message pair."""
        missing = sorted(self.placeholders - variables.keys())
        if strict and missing:
            raise KeyError(
                f"Prompt '{self.name}@{self.version}' missing variables: {', '.join(missing)}"
            )

        def _replace(match: re.Match[str]) -> str:
            key = match.group(1)
            return str(variables[key]) if key in variables else match.group(0)

        return (
            _PLACEHOLDER_RE.sub(_replace, self.system),
            _PLACEHOLDER_RE.sub(_replace, self.user),
        )


@dataclass(frozen=True, slots=True)
class ContextChunk:
    """Discrete piece of source, schema, or diagnostic context for packing."""

    chunk_id: str
    content: str
    source: str = ""
    kind: str = "code"
    priority: int = 50
    pinned: bool = False
    metadata: Mapping[str, str] = field(default_factory=dict)

    @property
    def digest(self) -> str:
        """Content fingerprint used for deduplication."""
        return hashlib.sha256(self.content.strip().encode("utf-8")).hexdigest()[:16]

    def token_count(self, chars_per_token: float = 4.0) -> int:
        """Estimate token usage including a compact header."""
        header = self._header()
        return estimate_tokens(f"{header}\n{self.content}", chars_per_token)

    def _header(self) -> str:
        label = self.source or self.chunk_id
        return f"### [{self.kind}] {label}"

    def format(self) -> str:
        """Format this chunk for inclusion in a prompt body."""
        return f"{self._header()}\n{self.content.rstrip()}"


@dataclass(frozen=True, slots=True)
class PackedContext:
    """Result of packing context chunks into a token budget."""

    text: str
    token_estimate: int
    budget: int
    included_ids: tuple[str, ...]
    dropped_ids: tuple[str, ...]
    truncated_ids: tuple[str, ...]

    @property
    def utilization(self) -> float:
        """Fraction of the token budget consumed by the packed context."""
        if self.budget <= 0:
            return 0.0
        return min(1.0, self.token_estimate / self.budget)


class PromptRegistry:
    """In-memory registry storing versioned prompt templates."""

    def __init__(self) -> None:
        self._templates: dict[str, dict[str, PromptTemplate]] = {}
        self._latest: dict[str, str] = {}

    def register(self, template: PromptTemplate, *, overwrite: bool = False) -> None:
        """Register a prompt template under its name and version."""
        versions = self._templates.setdefault(template.name, {})
        if template.version in versions and not overwrite:
            raise ValueError(
                f"Prompt '{template.name}@{template.version}' is already registered"
            )
        versions[template.version] = template
        self._latest[template.name] = template.version

    def get(self, name: str, version: str | None = None) -> PromptTemplate:
        """Retrieve a template by name and optional version (defaults to latest)."""
        if name not in self._templates:
            raise KeyError(f"Unknown prompt template: '{name}'")
        chosen = version if version is not None else self._latest[name]
        if chosen not in self._templates[name]:
            raise KeyError(f"Unknown version '{chosen}' for prompt '{name}'")
        return self._templates[name][chosen]

    def list_templates(self, tag: str | None = None) -> list[PromptTemplate]:
        """Return latest versions of registered templates, optionally filtered by tag."""
        results: list[PromptTemplate] = []
        for name in sorted(self._templates):
            template = self._templates[name][self._latest[name]]
            if tag is None or tag in template.tags:
                results.append(template)
        return results

    def versions_of(self, name: str) -> tuple[str, ...]:
        """Return all registered versions for a template name."""
        if name not in self._templates:
            raise KeyError(f"Unknown prompt template: '{name}'")
        return tuple(sorted(self._templates[name]))


class ContextPacker:
    """Packs prioritized context chunks into a strict token budget."""

    def __init__(
        self,
        *,
        chars_per_token: float = 4.0,
        separator: str = "\n\n",
        allow_truncate: bool = True,
        min_truncated_chars: int = 80,
    ) -> None:
        if chars_per_token <= 0:
            raise ValueError("chars_per_token must be positive")
        self.chars_per_token = chars_per_token
        self.separator = separator
        self.allow_truncate = allow_truncate
        self.min_truncated_chars = max(20, min_truncated_chars)

    def pack(self, chunks: Sequence[ContextChunk], budget: int) -> PackedContext:
        """Select, deduplicate, and format chunks to fit within ``budget`` tokens."""
        if budget < 0:
            raise ValueError("budget must be non-negative")
        deduped = self._deduplicate(chunks)
        ordered = sorted(
            deduped,
            key=lambda c: (not c.pinned, -c.priority, c.chunk_id),
        )

        included_blocks: list[str] = []
        included_ids: list[str] = []
        dropped_ids: list[str] = []
        truncated_ids: list[str] = []
        sep_tokens = estimate_tokens(self.separator, self.chars_per_token)
        used = 0

        for chunk in ordered:
            formatted = chunk.format()
            extra_sep = sep_tokens if included_blocks else 0
            cost = estimate_tokens(formatted, self.chars_per_token) + extra_sep

            if used + cost <= budget:
                included_blocks.append(formatted)
                included_ids.append(chunk.chunk_id)
                used += cost
                continue

            remaining = budget - used - extra_sep
            if self.allow_truncate and remaining > 0:
                clipped = self._truncate_chunk(chunk, remaining)
                if clipped is not None:
                    included_blocks.append(clipped)
                    included_ids.append(chunk.chunk_id)
                    truncated_ids.append(chunk.chunk_id)
                    used += estimate_tokens(clipped, self.chars_per_token) + extra_sep
                    continue

            dropped_ids.append(chunk.chunk_id)

        text = self.separator.join(included_blocks)
        final_tokens = estimate_tokens(text, self.chars_per_token) if text else 0
        return PackedContext(
            text=text,
            token_estimate=min(final_tokens, budget) if budget > 0 else 0,
            budget=budget,
            included_ids=tuple(included_ids),
            dropped_ids=tuple(dropped_ids),
            truncated_ids=tuple(truncated_ids),
        )

    def _deduplicate(self, chunks: Sequence[ContextChunk]) -> list[ContextChunk]:
        by_digest: dict[str, ContextChunk] = {}
        for chunk in chunks:
            digest = chunk.digest
            existing = by_digest.get(digest)
            if existing is None or (chunk.pinned and not existing.pinned) or (
                chunk.pinned == existing.pinned and chunk.priority > existing.priority
            ):
                by_digest[digest] = chunk
        return list(by_digest.values())

    def _truncate_chunk(self, chunk: ContextChunk, token_budget: int) -> str | None:
        header = chunk._header()
        marker = "\n... [truncated]"
        max_chars = int(token_budget * self.chars_per_token)
        overhead = len(header) + 1 + len(marker)
        available = max_chars - overhead
        if available < self.min_truncated_chars:
            return None
        trimmed = chunk.content[:available].rstrip()
        newline = trimmed.rfind("\n")
        if newline >= self.min_truncated_chars:
            trimmed = trimmed[:newline].rstrip()
        return f"{header}\n{trimmed}{marker}"


def build_default_registry() -> PromptRegistry:
    """Create a prompt registry populated with default test-generation prompts."""
    registry = PromptRegistry()
    registry.register(
        PromptTemplate(
            name="unit_tests",
            version="1.0.0",
            description="Generate deterministic unit tests for Python functions or classes.",
            tags=("unit", "python", "generation"),
            system=(
                "You are a senior software testing engineer. Produce concise, deterministic "
                "Python unit tests using stdlib unittest or pytest with zero network access."
            ),
            user=(
                "Target framework: {framework}\n"
                "Symbol under test: {target}\n\n"
                "Context:\n{context}\n\n"
                "Requirements:\n{requirements}"
            ),
        )
    )
    registry.register(
        PromptTemplate(
            name="edge_cases",
            version="1.0.0",
            description="Identify high-risk boundary and negative test cases.",
            tags=("edge", "boundary", "analysis"),
            system=(
                "You analyze function signatures and contracts to surface boundary, null, "
                "empty, overflow, and invariant-breaking inputs."
            ),
            user="Function contract:\n{context}\n\nList edge cases for {target} as JSON.",
        )
    )
    registry.register(
        PromptTemplate(
            name="contract_tests",
            version="1.0.0",
            description="Derive REST/OpenAPI contract checks for endpoint specifications.",
            tags=("contract", "api", "openapi"),
            system=(
                "You generate schema-validated API contract tests verifying status codes, "
                "headers, response structures, and negative error handling."
            ),
            user="OpenAPI excerpt:\n{context}\n\nGenerate tests covering: {operations}",
        )
    )
    return registry
