"""Rule-based repair patch proposal engine for failing tests."""

from __future__ import annotations

from dataclasses import dataclass
import difflib
import re

from aite.analysis.stacktrace import ParsedStackTrace

_KEY_ERROR_RE = re.compile(r"""^['"]([^'"]+)['"]$""")
_ATTR_NONE_RE = re.compile(r"'NoneType' object has no attribute '([^']+)'")
_ASSERT_EQ_RE = re.compile(r"assert\s+([^\s=]+)\s*==\s*([^\s=]+)")
_MISSING_ARG_RE = re.compile(r"missing \d+ required positional argument[s]?: '([^']+)'")
_IMPORT_RE = re.compile(r"No module named '([^']+)'")


@dataclass(frozen=True, slots=True)
class RepairContext:
    """Context provided when proposing candidate patches for a failure."""

    file_path: str
    source: str
    trace: ParsedStackTrace
    test_id: str = ""


@dataclass(frozen=True, slots=True)
class RepairPatch:
    """A ranked candidate fix expressed as a unified diff."""

    patch_id: str
    strategy: str
    title: str
    file_path: str
    unified_diff: str
    confidence: float
    rationale: str
    risk: str = "low"


class RepairPatchProposer:
    """Generates safe, reviewable unified-diff repair proposals for common failures."""

    def __init__(self, max_proposals: int = 3) -> None:
        self.max_proposals = max(1, max_proposals)

    def propose(self, ctx: RepairContext) -> list[RepairPatch]:
        """Return ranked repair patch proposals derived from the trace and source."""
        proposals: list[RepairPatch] = []
        exc = ctx.trace.exception_type
        msg = ctx.trace.message
        frame = ctx.trace.top_app_frame
        lineno = frame.lineno if frame is not None else 1

        if exc == "KeyError":
            proposals.extend(self._propose_key_error(ctx, lineno, msg))
        elif exc == "AttributeError":
            proposals.extend(self._propose_none_attribute(ctx, lineno, msg))
        elif exc == "AssertionError":
            proposals.extend(self._propose_assertion_update(ctx, lineno))
        elif exc == "ZeroDivisionError":
            proposals.extend(self._propose_zero_division_guard(ctx, lineno))
        elif exc == "TypeError":
            proposals.extend(self._propose_missing_arg(ctx, lineno, msg))
        elif exc in {"ModuleNotFoundError", "ImportError"}:
            proposals.extend(self._propose_import_note(ctx, lineno, msg))

        if not proposals:
            proposals.append(self._propose_generic_guard(ctx, lineno))

        proposals.sort(key=lambda p: (-p.confidence, p.patch_id))
        return proposals[: self.max_proposals]

    def _propose_key_error(
        self,
        ctx: RepairContext,
        lineno: int,
        msg: str,
    ) -> list[RepairPatch]:
        match = _KEY_ERROR_RE.match(msg.strip())
        if not match:
            return []
        key = match.group(1)
        lines = ctx.source.splitlines(keepends=True)
        idx = _clamp_index(lineno, len(lines))
        if idx is None:
            return []
        original = lines[idx]
        pattern = re.compile(rf"\[['\"]{re.escape(key)}['\"]\]")
        if not pattern.search(original):
            return []
        updated = pattern.sub(f'.get("{key}")', original, count=1)
        diff = _make_diff(ctx.file_path, lines, idx, updated)
        return [
            RepairPatch(
                patch_id="RP-KEY-01",
                strategy="safe_dict_get",
                title=f'Replace missing key lookup ["{key}"] with .get("{key}")',
                file_path=ctx.file_path,
                unified_diff=diff,
                confidence=0.78,
                rationale=(
                    f"KeyError '{key}' occurred on line {idx + 1}; using .get() prevents "
                    "crashing when the key is optional."
                ),
                risk="low",
            )
        ]

    def _propose_none_attribute(
        self,
        ctx: RepairContext,
        lineno: int,
        msg: str,
    ) -> list[RepairPatch]:
        match = _ATTR_NONE_RE.search(msg)
        if not match:
            return []
        attr = match.group(1)
        lines = ctx.source.splitlines(keepends=True)
        idx = _clamp_index(lineno, len(lines))
        if idx is None:
            return []
        original = lines[idx]
        expr_match = re.search(rf"\b([A-Za-z_][A-Za-z0-9_]*)\.{re.escape(attr)}\b", original)
        if not expr_match:
            return []
        var = expr_match.group(1)
        indent = original[: len(original) - len(original.lstrip())]
        replacement = (
            f"{indent}if {var} is None:\n"
            f"{indent}    raise ValueError(\"{var} must not be None\")\n"
            f"{original}"
        )
        diff = _make_diff(ctx.file_path, lines, idx, replacement)
        return [
            RepairPatch(
                patch_id="RP-NONE-01",
                strategy="explicit_none_guard",
                title=f"Guard against None before accessing `{var}.{attr}`",
                file_path=ctx.file_path,
                unified_diff=diff,
                confidence=0.72,
                rationale=(
                    f"AttributeError on '{attr}' indicates `{var}` evaluated to None "
                    f"at line {idx + 1}."
                ),
                risk="low",
            )
        ]

    def _propose_assertion_update(self, ctx: RepairContext, lineno: int) -> list[RepairPatch]:
        lines = ctx.source.splitlines(keepends=True)
        idx = _clamp_index(lineno, len(lines))
        if idx is None:
            return []
        original = lines[idx]
        match = _ASSERT_EQ_RE.search(original)
        if not match:
            return []
        indent = original[: len(original) - len(original.lstrip())]
        lhs, rhs = match.group(1), match.group(2)
        updated = f"{indent}assert {lhs} == {rhs}, f\"expected {{{rhs}!r}}, got {{{lhs}!r}}\"\n"
        diff = _make_diff(ctx.file_path, lines, idx, updated)
        return [
            RepairPatch(
                patch_id="RP-ASSERT-01",
                strategy="diagnostic_assertion",
                title="Annotate assertion with diagnostic failure message",
                file_path=ctx.file_path,
                unified_diff=diff,
                confidence=0.52,
                rationale="Improves failure observability without weakening test expectations.",
                risk="low",
            )
        ]

    def _propose_zero_division_guard(self, ctx: RepairContext, lineno: int) -> list[RepairPatch]:
        lines = ctx.source.splitlines(keepends=True)
        idx = _clamp_index(lineno, len(lines))
        if idx is None:
            return []
        original = lines[idx]
        div_match = re.search(r"/\s*([A-Za-z_][A-Za-z0-9_]*)", original)
        if not div_match:
            return []
        divisor = div_match.group(1)
        indent = original[: len(original) - len(original.lstrip())]
        replacement = (
            f"{indent}if {divisor} == 0:\n"
            f"{indent}    raise ValueError(\"{divisor} must be non-zero\")\n"
            f"{original}"
        )
        diff = _make_diff(ctx.file_path, lines, idx, replacement)
        return [
            RepairPatch(
                patch_id="RP-DIV-01",
                strategy="zero_division_guard",
                title=f"Validate `{divisor}` is non-zero before division",
                file_path=ctx.file_path,
                unified_diff=diff,
                confidence=0.74,
                rationale=f"ZeroDivisionError at line {idx + 1} with divisor `{divisor}`.",
                risk="low",
            )
        ]

    def _propose_missing_arg(
        self,
        ctx: RepairContext,
        lineno: int,
        msg: str,
    ) -> list[RepairPatch]:
        match = _MISSING_ARG_RE.search(msg)
        if not match:
            return []
        arg_name = match.group(1)
        lines = ctx.source.splitlines(keepends=True)
        idx = _clamp_index(lineno, len(lines))
        if idx is None:
            return []
        original = lines[idx]
        indent = original[: len(original) - len(original.lstrip())]
        commented = f"{indent}# TODO(repair): supply required argument '{arg_name}'\n{original}"
        diff = _make_diff(ctx.file_path, lines, idx, commented)
        return [
            RepairPatch(
                patch_id="RP-ARG-01",
                strategy="missing_argument_marker",
                title=f"Annotate missing required argument `{arg_name}`",
                file_path=ctx.file_path,
                unified_diff=diff,
                confidence=0.45,
                rationale="Function signature requires an argument absent at the call site.",
                risk="medium",
            )
        ]

    def _propose_import_note(
        self,
        ctx: RepairContext,
        lineno: int,
        msg: str,
    ) -> list[RepairPatch]:
        match = _IMPORT_RE.search(msg)
        mod = match.group(1) if match else "unknown"
        lines = ctx.source.splitlines(keepends=True)
        idx = _clamp_index(lineno, len(lines))
        if idx is None:
            return []
        original = lines[idx]
        commented = f"# TODO(repair): install or fix import path for '{mod}'\n{original}"
        diff = _make_diff(ctx.file_path, lines, idx, commented)
        return [
            RepairPatch(
                patch_id="RP-IMP-01",
                strategy="import_diagnostic",
                title=f"Flag unresolved module import `{mod}`",
                file_path=ctx.file_path,
                unified_diff=diff,
                confidence=0.42,
                rationale=f"Runtime could not resolve module `{mod}`.",
                risk="low",
            )
        ]

    def _propose_generic_guard(self, ctx: RepairContext, lineno: int) -> list[RepairPatch]:
        lines = ctx.source.splitlines(keepends=True)
        idx = _clamp_index(lineno, len(lines)) or 0
        original = lines[idx] if lines else ""
        commented = (
            f"# TODO(repair): investigate {ctx.trace.exception_type} at line {lineno}\n"
            f"{original}"
        )
        diff = _make_diff(ctx.file_path, lines, idx, commented)
        return [
            RepairPatch(
                patch_id="RP-GEN-01",
                strategy="manual_review_marker",
                title=f"Mark line {lineno} for manual investigation",
                file_path=ctx.file_path,
                unified_diff=diff,
                confidence=0.25,
                rationale="No high-confidence automated repair matched the failure signature.",
                risk="low",
            )
        ]


def _clamp_index(lineno: int, length: int) -> int | None:
    if length <= 0:
        return None
    return max(0, min(length - 1, lineno - 1))


def _make_diff(file_path: str, lines: list[str], idx: int, replacement: str) -> str:
    after = list(lines)
    if after:
        after[idx] = replacement
    else:
        after = [replacement]
    diff_lines = difflib.unified_diff(
        lines,
        after,
        fromfile=f"a/{file_path}",
        tofile=f"b/{file_path}",
        n=2,
    )
    return "".join(diff_lines)
