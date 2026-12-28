"""Multi-language stack trace parser and deterministic frame normalizer."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import re
from typing import Sequence

_PY_FRAME_RE = re.compile(
    r'^\s*File "(?P<file>[^"]+)", line (?P<line>\d+)(?:, in (?P<func>[^\n]+))?'
)
_PY_EXC_RE = re.compile(
    r"^(?P<exc>[A-Za-z_][A-Za-z0-9_\.]*(?:Error|Exception|Warning|Exit|Interrupt)?)(?::\s*(?P<msg>.*))?$"
)
_JS_FRAME_WITH_FN_RE = re.compile(
    r"^\s*at\s+(?P<func>[^\s(]+)\s+\((?P<file>.+?):(?P<line>\d+):(?P<col>\d+)\)\s*$"
)
_JS_FRAME_ANON_RE = re.compile(
    r"^\s*at\s+(?P<file>.+?):(?P<line>\d+):(?P<col>\d+)\s*$"
)
_JAVA_FRAME_RE = re.compile(
    r"^\s*at\s+(?P<func>[A-Za-z0-9_.$<>]+)\((?P<file>[^:()]+):(?P<line>\d+)\)\s*$"
)
_JAVA_EXC_RE = re.compile(
    r"^(?:Caused by:\s*)?(?P<exc>[a-zA-Z0-9_.$]+(?:Exception|Error|Throwable))(?::\s*(?P<msg>.*))?$"
)

_HEX_ADDR_RE = re.compile(r"0x[0-9a-fA-F]+")
_UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
_TIMESTAMP_RE = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?Z?")
_NUMBER_RE = re.compile(r"\b\d+\b")

_STDLIB_HINTS = (
    "/lib/python",
    "site-packages/",
    "node_modules/",
    "<frozen ",
    "java.base/",
    "java.lang.",
    "jdk.internal.",
    "internal/",
    "node:",
)


@dataclass(frozen=True, slots=True)
class StackFrame:
    """Single parsed frame from a stack trace."""

    filename: str
    lineno: int
    function: str
    column: int | None = None
    code: str | None = None
    is_internal: bool = False

    def normalized_path(self, strip_prefixes: Sequence[str] = ()) -> str:
        """Normalize path separators and strip configured absolute prefixes."""
        path = self.filename.replace("\\", "/")
        for prefix in strip_prefixes:
            norm_prefix = prefix.replace("\\", "/").rstrip("/") + "/"
            if path.startswith(norm_prefix):
                path = path[len(norm_prefix) :]
                break
        if "/src/" in path:
            path = "src/" + path.split("/src/", 1)[1]
        elif "/tests/" in path:
            path = "tests/" + path.split("/tests/", 1)[1]
        return path

    def canonical_key(self, strip_prefixes: Sequence[str] = ()) -> str:
        """Return a stable frame identity independent of line drift."""
        return f"{self.normalized_path(strip_prefixes)}::{self.function}"


@dataclass(frozen=True, slots=True)
class ParsedStackTrace:
    """Structured representation of a parsed exception trace."""

    language: str
    exception_type: str
    message: str
    frames: tuple[StackFrame, ...]
    raw: str
    normalized_message: str = ""
    signature: str = ""
    metadata: dict[str, str] = field(default_factory=dict)

    @property
    def app_frames(self) -> tuple[StackFrame, ...]:
        """Return frames believed to belong to user/application code."""
        return tuple(frame for frame in self.frames if not frame.is_internal)

    @property
    def top_app_frame(self) -> StackFrame | None:
        """Return the innermost application frame when available."""
        app = self.app_frames
        if not app:
            return self.frames[-1] if self.frames else None
        return app[-1] if self.language == "python" else app[0]


def normalize_error_message(message: str) -> str:
    """Scrub volatile tokens (addresses, UUIDs, timestamps, numbers) from a message."""
    cleaned = _UUID_RE.sub("<uuid>", message)
    cleaned = _TIMESTAMP_RE.sub("<timestamp>", cleaned)
    cleaned = _HEX_ADDR_RE.sub("<addr>", cleaned)
    cleaned = _NUMBER_RE.sub("<n>", cleaned)
    return " ".join(cleaned.split()).strip()


def _is_internal_frame(filename: str, function: str) -> bool:
    norm = filename.replace("\\", "/")
    if any(hint in norm for hint in _STDLIB_HINTS):
        return True
    if any(hint in function for hint in ("java.lang.", "jdk.internal.", "pytest.")):
        return True
    return norm.startswith("node:")


class FrameNormalizer:
    """Computes stable signatures and normalized views for parsed stack traces."""

    def __init__(self, strip_prefixes: Sequence[str] = (), max_signature_frames: int = 5) -> None:
        self.strip_prefixes = tuple(strip_prefixes)
        self.max_signature_frames = max(1, max_signature_frames)

    def normalize(self, trace: ParsedStackTrace) -> ParsedStackTrace:
        """Attach a normalized message and deterministic SHA-256 signature."""
        norm_msg = normalize_error_message(trace.message)
        relevant = list(trace.app_frames or trace.frames)
        if trace.language == "python":
            relevant.reverse()
        key_frames = [
            frame.canonical_key(self.strip_prefixes)
            for frame in relevant[: self.max_signature_frames]
        ]
        payload = "\n".join([trace.language, trace.exception_type, norm_msg, *key_frames])
        signature = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
        return ParsedStackTrace(
            language=trace.language,
            exception_type=trace.exception_type,
            message=trace.message,
            frames=trace.frames,
            raw=trace.raw,
            normalized_message=norm_msg,
            signature=signature,
            metadata=dict(trace.metadata),
        )


class StackTraceParser:
    """Parses Python, JavaScript/TypeScript, and Java stack traces."""

    def __init__(self, normalizer: FrameNormalizer | None = None) -> None:
        self.normalizer = normalizer or FrameNormalizer()

    def parse(self, raw_text: str) -> ParsedStackTrace:
        """Detect language and parse raw trace text into a normalized structure."""
        text = raw_text.strip()
        if not text:
            return self.normalizer.normalize(
                ParsedStackTrace("unknown", "UnknownError", "", (), raw_text)
            )
        if 'File "' in text and "Traceback" in text or _has_match(text, _PY_FRAME_RE):
            parsed = self._parse_python(text)
        elif _has_match(text, _JS_FRAME_WITH_FN_RE) or _has_match(text, _JS_FRAME_ANON_RE):
            parsed = self._parse_javascript(text)
        elif _has_match(text, _JAVA_FRAME_RE):
            parsed = self._parse_java(text)
        else:
            first_line = text.splitlines()[0].strip()
            exc_type, msg = _split_exception_line(first_line)
            parsed = ParsedStackTrace("unknown", exc_type, msg, (), raw_text)
        return self.normalizer.normalize(parsed)

    def _parse_python(self, text: str) -> ParsedStackTrace:
        lines = text.splitlines()
        frames: list[StackFrame] = []
        idx = 0
        while idx < len(lines):
            match = _PY_FRAME_RE.match(lines[idx])
            if match:
                code: str | None = None
                if idx + 1 < len(lines) and lines[idx + 1].startswith("    "):
                    code = lines[idx + 1].strip()
                    idx += 1
                filename = match.group("file")
                func = (match.group("func") or "<module>").strip()
                frames.append(
                    StackFrame(
                        filename=filename,
                        lineno=int(match.group("line")),
                        function=func,
                        code=code,
                        is_internal=_is_internal_frame(filename, func),
                    )
                )
            idx += 1
        exc_type, msg = "Exception", ""
        for line in reversed(lines):
            stripped = line.strip()
            if not stripped or stripped.startswith("^"):
                continue
            exc_match = _PY_EXC_RE.match(stripped)
            if exc_match:
                exc_type = exc_match.group("exc")
                msg = (exc_match.group("msg") or "").strip()
                break
        return ParsedStackTrace("python", exc_type, msg, tuple(frames), text)

    def _parse_javascript(self, text: str) -> ParsedStackTrace:
        lines = text.splitlines()
        frames: list[StackFrame] = []
        exc_type, msg = "Error", ""
        for line in lines:
            match = _JS_FRAME_WITH_FN_RE.match(line)
            if match:
                func = match.group("func")
                filename = match.group("file")
                frames.append(
                    StackFrame(
                        filename=filename,
                        lineno=int(match.group("line")),
                        function=func,
                        column=int(match.group("col")),
                        is_internal=_is_internal_frame(filename, func),
                    )
                )
                continue
            anon = _JS_FRAME_ANON_RE.match(line)
            if anon:
                filename = anon.group("file")
                frames.append(
                    StackFrame(
                        filename=filename,
                        lineno=int(anon.group("line")),
                        function="<anonymous>",
                        column=int(anon.group("col")),
                        is_internal=_is_internal_frame(filename, "<anonymous>"),
                    )
                )
                continue
            if not frames and exc_type == "Error" and not msg and line.strip():
                exc_type, msg = _split_exception_line(line.strip())
        return ParsedStackTrace("javascript", exc_type, msg, tuple(frames), text)

    def _parse_java(self, text: str) -> ParsedStackTrace:
        lines = text.splitlines()
        frames: list[StackFrame] = []
        exc_type, msg = "Throwable", ""
        for line in lines:
            frame_match = _JAVA_FRAME_RE.match(line)
            if frame_match:
                func = frame_match.group("func")
                filename = frame_match.group("file")
                frames.append(
                    StackFrame(
                        filename=filename,
                        lineno=int(frame_match.group("line")),
                        function=func,
                        is_internal=_is_internal_frame(filename, func),
                    )
                )
                continue
            exc_match = _JAVA_EXC_RE.match(line.strip())
            if exc_match and not frames:
                exc_type = exc_match.group("exc")
                msg = (exc_match.group("msg") or "").strip()
        return ParsedStackTrace("java", exc_type, msg, tuple(frames), text)


def _has_match(text: str, pattern: re.Pattern[str]) -> bool:
    return any(pattern.match(line) for line in text.splitlines())


def _split_exception_line(line: str) -> tuple[str, str]:
    if ":" in line:
        head, tail = line.split(":", 1)
        if head.strip() and " " not in head.strip():
            return head.strip(), tail.strip()
    return "Error", line
