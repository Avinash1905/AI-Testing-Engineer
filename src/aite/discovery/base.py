"""Scanner protocol, index dataclasses, and base repository indexer."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from aite.core.cache import content_hash
from aite.core.exceptions import UnsupportedLanguageError
from aite.core.utils import iter_source_files, relative_posix, safe_read_text


class Language(str, Enum):
    """Supported programming languages for static discovery."""

    PYTHON = "python"
    JAVASCRIPT = "javascript"
    TYPESCRIPT = "typescript"
    JAVA = "java"
    GO = "go"
    UNKNOWN = "unknown"


EXTENSION_LANGUAGE_MAP: dict[str, Language] = {
    ".py": Language.PYTHON,
    ".pyi": Language.PYTHON,
    ".js": Language.JAVASCRIPT,
    ".jsx": Language.JAVASCRIPT,
    ".mjs": Language.JAVASCRIPT,
    ".cjs": Language.JAVASCRIPT,
    ".ts": Language.TYPESCRIPT,
    ".tsx": Language.TYPESCRIPT,
    ".mts": Language.TYPESCRIPT,
    ".cts": Language.TYPESCRIPT,
    ".java": Language.JAVA,
    ".go": Language.GO,
}


def detect_language(path: str | Path) -> Language:
    """Infer :class:`Language` from a file path extension."""
    return EXTENSION_LANGUAGE_MAP.get(Path(path).suffix.lower(), Language.UNKNOWN)


class SymbolKind(str, Enum):
    """Structural kind of a discovered source symbol."""

    MODULE = "module"
    CLASS = "class"
    INTERFACE = "interface"
    STRUCT = "struct"
    ENUM = "enum"
    FUNCTION = "function"
    METHOD = "method"
    CONSTANT = "constant"


@dataclass(frozen=True, slots=True)
class SymbolRecord:
    """Indexed metadata for a single function, method, class, or type symbol."""

    name: str
    qualified_name: str
    kind: SymbolKind
    file_path: str
    start_line: int
    end_line: int
    language: Language
    signature: str = ""
    docstring: str = ""
    parameters: tuple[str, ...] = ()
    return_type: str | None = None
    decorators: tuple[str, ...] = ()
    parent: str | None = None
    is_async: bool = False
    is_public: bool = True
    complexity: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def line_count(self) -> int:
        return max(1, self.end_line - self.start_line + 1)

    def contains_line(self, line: int) -> bool:
        return self.start_line <= line <= self.end_line

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "qualified_name": self.qualified_name,
            "kind": self.kind.value,
            "file_path": self.file_path,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "language": self.language.value,
            "signature": self.signature,
            "parameters": list(self.parameters),
            "return_type": self.return_type,
            "decorators": list(self.decorators),
            "parent": self.parent,
            "is_async": self.is_async,
            "is_public": self.is_public,
            "complexity": self.complexity,
        }


@dataclass(frozen=True, slots=True)
class ImportRecord:
    """Indexed import/require statement linking modules together."""

    module: str
    names: tuple[str, ...] = ()
    alias: str | None = None
    line: int = 1
    is_relative: bool = False
    level: int = 0


@dataclass(frozen=True, slots=True)
class CallSite:
    """Observed invocation site inside a function or module body."""

    caller: str
    callee: str
    file_path: str
    line: int


@dataclass(frozen=True, slots=True)
class FileIndex:
    """Complete static discovery index for a single source file."""

    path: str
    language: Language
    content_sha256: str
    line_count: int
    symbols: tuple[SymbolRecord, ...] = ()
    imports: tuple[ImportRecord, ...] = ()
    calls: tuple[CallSite, ...] = ()
    parse_errors: tuple[str, ...] = ()

    @property
    def public_symbols(self) -> tuple[SymbolRecord, ...]:
        return tuple(sym for sym in self.symbols if sym.is_public)

    def symbols_at_line(self, line: int) -> list[SymbolRecord]:
        return [sym for sym in self.symbols if sym.contains_line(line)]

    def enclosing_symbol(self, line: int) -> SymbolRecord | None:
        matches = self.symbols_at_line(line)
        if not matches:
            return None
        return min(matches, key=lambda sym: sym.line_count)


@dataclass(slots=True)
class RepositoryIndex:
    """Aggregated index across all scanned files in a repository."""

    root: str
    files: dict[str, FileIndex] = field(default_factory=dict)

    def add_file(self, file_index: FileIndex) -> None:
        self.files[file_index.path] = file_index

    @property
    def total_symbols(self) -> int:
        return sum(len(f.symbols) for f in self.files.values())

    @property
    def total_lines(self) -> int:
        return sum(f.line_count for f in self.files.values())

    def all_symbols(self) -> list[SymbolRecord]:
        out: list[SymbolRecord] = []
        for file_index in self.files.values():
            out.extend(file_index.symbols)
        return out

    def find_symbol(self, name: str) -> list[SymbolRecord]:
        return [
            sym
            for sym in self.all_symbols()
            if sym.name == name or sym.qualified_name == name or sym.qualified_name.endswith(f".{name}")
        ]

    def summary(self) -> dict[str, Any]:
        by_lang: dict[str, int] = {}
        for item in self.files.values():
            by_lang[item.language.value] = by_lang.get(item.language.value, 0) + 1
        return {
            "root": self.root,
            "file_count": len(self.files),
            "total_lines": self.total_lines,
            "total_symbols": self.total_symbols,
            "languages": dict(sorted(by_lang.items())),
        }


@runtime_checkable
class SourceScanner(Protocol):
    """Protocol implemented by language-specific source scanners."""

    @property
    def languages(self) -> frozenset[Language]: ...

    def supports(self, path: str | Path) -> bool: ...

    def scan_source(self, source: str, file_path: str) -> FileIndex: ...


class BaseASTIndexer:
    """Coordinates multiple :class:`SourceScanner` implementations over a repo."""

    def __init__(self, scanners: Iterable[SourceScanner] = ()) -> None:
        self._scanners: list[SourceScanner] = list(scanners)

    def register_scanner(self, scanner: SourceScanner) -> None:
        self._scanners.append(scanner)

    def scanner_for(self, path: str | Path) -> SourceScanner | None:
        for scanner in self._scanners:
            if scanner.supports(path):
                return scanner
        return None

    def scan_file(self, root: Path, file_path: Path) -> FileIndex:
        scanner = self.scanner_for(file_path)
        if scanner is None:
            raise UnsupportedLanguageError(
                f"No scanner registered for {file_path}",
                context={"path": str(file_path), "language": detect_language(file_path).value},
            )
        rel_path = relative_posix(root, file_path)
        source = safe_read_text(file_path)
        if source is None:
            return FileIndex(
                path=rel_path,
                language=detect_language(file_path),
                content_sha256="",
                line_count=0,
                parse_errors=("File is binary, unreadable, or exceeds size limit",),
            )
        return scanner.scan_source(source, rel_path)

    def index_repository(
        self,
        root: Path,
        *,
        exclude_globs: Sequence[str] = (),
        max_file_size_bytes: int = 1_048_576,
    ) -> RepositoryIndex:
        resolved_root = Path(root).resolve()
        repo_index = RepositoryIndex(root=str(resolved_root))
        for file_path in iter_source_files(
            resolved_root,
            exclude_globs=exclude_globs,
            max_file_size_bytes=max_file_size_bytes,
        ):
            scanner = self.scanner_for(file_path)
            if scanner is None:
                continue
            repo_index.add_file(self.scan_file(resolved_root, file_path))
        return repo_index

    @staticmethod
    def build_file_header(source: str, file_path: str, language: Language) -> tuple[str, int]:
        return content_hash(source), len(source.splitlines())


__all__ = [
    "EXTENSION_LANGUAGE_MAP",
    "BaseASTIndexer",
    "CallSite",
    "FileIndex",
    "ImportRecord",
    "Language",
    "RepositoryIndex",
    "SourceScanner",
    "SymbolKind",
    "SymbolRecord",
    "detect_language",
]
