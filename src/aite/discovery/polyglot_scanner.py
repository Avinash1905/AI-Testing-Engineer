"""Pure-stdlib symbol scanners for Java and Go source files."""

from __future__ import annotations

import re
from pathlib import Path

from aite.core.cache import content_hash
from aite.discovery.base import (
    CallSite,
    FileIndex,
    ImportRecord,
    Language,
    SymbolKind,
    SymbolRecord,
    detect_language,
)

_JAVA_PACKAGE_RE = re.compile(r"^\s*package\s+([A-Za-z0-9_.]+)\s*;", re.MULTILINE)
_JAVA_IMPORT_RE = re.compile(r"^\s*import\s+(?:static\s+)?([A-Za-z0-9_.*]+)\s*;", re.MULTILINE)
_JAVA_TYPE_RE = re.compile(
    r"^\s*(?P<vis>public|protected|private)?\s*(?:abstract\s+|final\s+|static\s+)*(?P<kind>class|interface|enum|record)\s+(?P<name>[A-Za-z_]\w*)",
    re.MULTILINE,
)
_JAVA_METHOD_RE = re.compile(
    r"^\s*(?P<vis>public|protected|private)?\s*(?:static\s+|final\s+|synchronized\s+|abstract\s+|default\s+)*(?P<ret>[A-Za-z_][\w<>,\s\[\]?]*)\s+(?P<name>[A-Za-z_]\w*)\s*\((?P<params>[^)]*)\)\s*(?:throws\s+[^{;]+)?\{",
)

_GO_PACKAGE_RE = re.compile(r"^\s*package\s+([A-Za-z_]\w*)", re.MULTILINE)
_GO_SINGLE_IMPORT_RE = re.compile(r'^\s*import\s+(?:([A-Za-z_]\w*)\s+)?"([^"]+)"', re.MULTILINE)
_GO_BLOCK_IMPORT_RE = re.compile(r"import\s*\((.*?)\)", re.DOTALL)
_GO_IMPORT_ITEM_RE = re.compile(r'^\s*(?:([A-Za-z_.]\w*)\s+)?"([^"]+)"', re.MULTILINE)
_GO_TYPE_RE = re.compile(
    r"^\s*type\s+(?P<name>[A-Za-z_]\w*)\s+(?P<kind>struct|interface)\b", re.MULTILINE
)
_GO_FUNC_RE = re.compile(
    r"^\s*func\s+(?:\((?P<recv>[^)]+)\)\s*)?(?P<name>[A-Za-z_]\w*)\s*(?:\[[^\]]*\])?\s*\((?P<params>[^)]*)\)(?:\s*(?P<ret>[^{]+))?\s*\{",
    re.MULTILINE,
)

_CALL_RE = re.compile(r"\b([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*\(")
_KEYWORDS: frozenset[str] = frozenset(
    {
        "if",
        "for",
        "while",
        "switch",
        "catch",
        "return",
        "new",
        "func",
        "select",
        "defer",
        "go",
        "range",
        "case",
        "try",
        "throw",
    }
)
_COMPLEXITY_RE = re.compile(r"\b(if|else\s+if|for|while|case|catch|select)\b|&&|\|\|")


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _block_end(lines: list[str], start_idx: int) -> int:
    depth = 0
    seen = False
    for idx in range(start_idx, len(lines)):
        for ch in lines[idx]:
            if ch == "{":
                depth += 1
                seen = True
            elif ch == "}":
                depth -= 1
                if seen and depth <= 0:
                    return idx + 1
    return start_idx + 1


def _extract_calls(
    lines: list[str], symbols: list[SymbolRecord], file_path: str, module: str
) -> list[CallSite]:
    calls: list[CallSite] = []
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("//") or stripped.startswith("/*") or stripped.startswith("*"):
            continue
        lineno = idx + 1
        enclosing = [s for s in symbols if s.contains_line(lineno)]
        caller = (
            min(enclosing, key=lambda s: s.line_count).qualified_name
            if enclosing
            else module
        )
        for match in _CALL_RE.finditer(stripped):
            callee = match.group(1)
            head = callee.split(".")[0]
            if head in _KEYWORDS or callee in _KEYWORDS:
                continue
            calls.append(CallSite(caller=caller, callee=callee, file_path=file_path, line=lineno))
    return calls


class JavaScanner:
    """``SourceScanner`` implementation for Java (``.java``) source files."""

    _LANGUAGES: frozenset[Language] = frozenset({Language.JAVA})

    @property
    def languages(self) -> frozenset[Language]:
        return self._LANGUAGES

    def supports(self, path: str | Path) -> bool:
        return Path(path).suffix.lower() == ".java"

    def scan_source(self, source: str, file_path: str) -> FileIndex:
        lines = source.splitlines()
        pkg_match = _JAVA_PACKAGE_RE.search(source)
        package = pkg_match.group(1) if pkg_match else ""
        imports = tuple(
            ImportRecord(module=m.group(1), line=_line_of(source, m.start()))
            for m in _JAVA_IMPORT_RE.finditer(source)
        )

        symbols: list[SymbolRecord] = []
        active_type: tuple[str, int, int] | None = None
        for match in _JAVA_TYPE_RE.finditer(source):
            name = match.group("name")
            raw_kind = match.group("kind")
            kind = {
                "interface": SymbolKind.INTERFACE,
                "enum": SymbolKind.ENUM,
            }.get(raw_kind, SymbolKind.CLASS)
            start_line = _line_of(source, match.start())
            end_line = _block_end(lines, start_line - 1)
            qname = f"{package}.{name}" if package else name
            symbols.append(
                SymbolRecord(
                    name=name,
                    qualified_name=qname,
                    kind=kind,
                    file_path=file_path,
                    start_line=start_line,
                    end_line=end_line,
                    language=Language.JAVA,
                    signature=f"{raw_kind} {name}",
                    is_public=match.group("vis") == "public",
                )
            )
            active_type = (name, start_line, end_line)
            for idx in range(start_line, min(end_line, len(lines))):
                m = _JAVA_METHOD_RE.match(lines[idx])
                if not m:
                    continue
                m_name = m.group("name")
                if m_name in _KEYWORDS or m_name == name:
                    continue
                m_start = idx + 1
                m_end = _block_end(lines, idx)
                m_body = "\n".join(lines[idx:m_end])
                ret = " ".join(m.group("ret").split())
                params_raw = " ".join(m.group("params").split())
                params = tuple(
                    p.strip().split()[-1]
                    for p in params_raw.split(",")
                    if p.strip()
                )
                parent = active_type[0] if active_type[1] <= m_start <= active_type[2] else None
                m_qname = f"{qname}.{m_name}" if parent else m_name
                symbols.append(
                    SymbolRecord(
                        name=m_name,
                        qualified_name=m_qname,
                        kind=SymbolKind.METHOD,
                        file_path=file_path,
                        start_line=m_start,
                        end_line=m_end,
                        language=Language.JAVA,
                        signature=f"{ret} {m_name}({params_raw})",
                        parameters=params,
                        return_type=ret,
                        parent=parent,
                        is_public=m.group("vis") == "public",
                        complexity=1 + len(_COMPLEXITY_RE.findall(m_body)),
                    )
                )

        calls = _extract_calls(lines, symbols, file_path, package or Path(file_path).stem)
        return FileIndex(
            path=file_path,
            language=Language.JAVA,
            content_sha256=content_hash(source),
            line_count=len(lines),
            symbols=tuple(sorted(symbols, key=lambda s: (s.start_line, s.name))),
            imports=imports,
            calls=tuple(calls),
        )


class GoScanner:
    """``SourceScanner`` implementation for Go (``.go``) source files."""

    _LANGUAGES: frozenset[Language] = frozenset({Language.GO})

    @property
    def languages(self) -> frozenset[Language]:
        return self._LANGUAGES

    def supports(self, path: str | Path) -> bool:
        return Path(path).suffix.lower() == ".go"

    def scan_source(self, source: str, file_path: str) -> FileIndex:
        lines = source.splitlines()
        pkg_match = _GO_PACKAGE_RE.search(source)
        package = pkg_match.group(1) if pkg_match else Path(file_path).stem

        imports: list[ImportRecord] = []
        for m in _GO_SINGLE_IMPORT_RE.finditer(source):
            imports.append(ImportRecord(module=m.group(2), alias=m.group(1), line=_line_of(source, m.start())))
        for block in _GO_BLOCK_IMPORT_RE.finditer(source):
            base_line = _line_of(source, block.start())
            for item in _GO_IMPORT_ITEM_RE.finditer(block.group(1)):
                imports.append(
                    ImportRecord(
                        module=item.group(2),
                        alias=item.group(1),
                        line=base_line + item.group(0).count("\n"),
                    )
                )

        symbols: list[SymbolRecord] = []
        for match in _GO_TYPE_RE.finditer(source):
            name = match.group("name")
            raw_kind = match.group("kind")
            kind = SymbolKind.INTERFACE if raw_kind == "interface" else SymbolKind.STRUCT
            start_line = _line_of(source, match.start())
            end_line = _block_end(lines, start_line - 1)
            symbols.append(
                SymbolRecord(
                    name=name,
                    qualified_name=f"{package}.{name}",
                    kind=kind,
                    file_path=file_path,
                    start_line=start_line,
                    end_line=end_line,
                    language=Language.GO,
                    signature=f"type {name} {raw_kind}",
                    is_public=name[0].isupper(),
                )
            )

        for match in _GO_FUNC_RE.finditer(source):
            name = match.group("name")
            recv_raw = (match.group("recv") or "").strip()
            params_raw = " ".join((match.group("params") or "").split())
            ret = " ".join((match.group("ret") or "").split()) or None
            start_line = _line_of(source, match.start())
            end_line = _block_end(lines, start_line - 1)
            body = "\n".join(lines[start_line - 1 : end_line])

            parent: str | None = None
            kind = SymbolKind.FUNCTION
            if recv_raw:
                kind = SymbolKind.METHOD
                parent = recv_raw.split()[-1].lstrip("*")
                qname = f"{package}.{parent}.{name}"
                sig = f"func ({recv_raw}) {name}({params_raw})"
            else:
                qname = f"{package}.{name}"
                sig = f"func {name}({params_raw})"
            if ret:
                sig += f" {ret}"

            params = tuple(
                p.strip().split()[0]
                for p in params_raw.split(",")
                if p.strip()
            )
            symbols.append(
                SymbolRecord(
                    name=name,
                    qualified_name=qname,
                    kind=kind,
                    file_path=file_path,
                    start_line=start_line,
                    end_line=end_line,
                    language=Language.GO,
                    signature=sig,
                    parameters=params,
                    return_type=ret,
                    parent=parent,
                    is_public=name[0].isupper(),
                    complexity=1 + len(_COMPLEXITY_RE.findall(body)),
                )
            )

        calls = _extract_calls(lines, symbols, file_path, package)
        return FileIndex(
            path=file_path,
            language=Language.GO,
            content_sha256=content_hash(source),
            line_count=len(lines),
            symbols=tuple(sorted(symbols, key=lambda s: (s.start_line, s.name))),
            imports=tuple(imports),
            calls=tuple(calls),
        )


class PolyglotScanner:
    """Unified scanner dispatching Java and Go files to specialized scanners."""

    _LANGUAGES: frozenset[Language] = frozenset({Language.JAVA, Language.GO})

    def __init__(self) -> None:
        self._java = JavaScanner()
        self._go = GoScanner()

    @property
    def languages(self) -> frozenset[Language]:
        return self._LANGUAGES

    def supports(self, path: str | Path) -> bool:
        return self._java.supports(path) or self._go.supports(path)

    def scan_source(self, source: str, file_path: str) -> FileIndex:
        lang = detect_language(file_path)
        if lang is Language.JAVA:
            return self._java.scan_source(source, file_path)
        if lang is Language.GO:
            return self._go.scan_source(source, file_path)
        raise ValueError(f"Unsupported polyglot file: {file_path}")


__all__ = ["GoScanner", "JavaScanner", "PolyglotScanner"]
