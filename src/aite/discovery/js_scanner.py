"""Regex and brace-tracking symbol scanner for JavaScript and TypeScript."""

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

_JS_EXTENSIONS: frozenset[str] = frozenset(
    {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}
)

_IMPORT_FROM_RE = re.compile(
    r"""^\s*import\s+(?:type\s+)?(?:(\*\s+as\s+[A-Za-z_$][\w$]*)|(\{[^}]*\})|([A-Za-z_$][\w$]*))?\s*(?:,\s*(?:\{([^}]*)\}|([A-Za-z_$][\w$]*)))?\s*from\s+['"]([^'"]+)['"]""",
    re.MULTILINE,
)
_REQUIRE_RE = re.compile(r"""require\(\s*['"]([^'"]+)['"]\s*\)""")
_FUNC_DECL_RE = re.compile(
    r"""^\s*(?P<export>export\s+(?:default\s+)?)?(?P<async>async\s+)?function\s*\*?\s*(?P<name>[A-Za-z_$][\w$]*)\s*(?:<[^>]*>)?\s*\((?P<params>[^)]*)\)(?:\s*:\s*(?P<ret>[^{=]+))?""",
    re.MULTILINE,
)
_ARROW_FUNC_RE = re.compile(
    r"""^\s*(?P<export>export\s+)?(?:const|let|var)\s+(?P<name>[A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*(?P<async>async\s+)?\((?P<params>[^)]*)\)(?:\s*:\s*(?P<ret>[^=]+))?\s*=>""",
    re.MULTILINE,
)
_CLASS_RE = re.compile(
    r"""^\s*(?P<export>export\s+(?:default\s+)?)?(?:abstract\s+)?class\s+(?P<name>[A-Za-z_$][\w$]*)(?:\s+extends\s+[A-Za-z_$][\w$.<>]*)?""",
    re.MULTILINE,
)
_INTERFACE_RE = re.compile(
    r"""^\s*(?P<export>export\s+)?interface\s+(?P<name>[A-Za-z_$][\w$]*)""",
    re.MULTILINE,
)
_METHOD_RE = re.compile(
    r"""^\s+(?:(?:public|private|protected|static|readonly|override|get|set)\s+)*(?P<async>async\s+)?(?P<name>[A-Za-z_$][\w$]*)\s*(?:<[^>]*>)?\s*\((?P<params>[^)]*)\)(?:\s*:\s*(?P<ret>[^{;]+))?\s*\{""",
)
_CALL_RE = re.compile(r"""\b([A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*)\s*\(""")
_CONTROL_KEYWORDS: frozenset[str] = frozenset(
    {
        "if",
        "for",
        "while",
        "switch",
        "catch",
        "return",
        "function",
        "typeof",
        "new",
        "await",
        "import",
        "export",
        "constructor",
        "super",
    }
)
_COMPLEXITY_RE = re.compile(r"""\b(if|else\s+if|for|while|case|catch)\b|&&|\|\||\?""")


def _strip_comments_preserve_lines(source: str) -> str:
    """Blank out single-line and block comments while keeping line numbers intact."""
    result: list[str] = []
    idx = 0
    length = len(source)
    in_single = False
    in_double = False
    in_template = False

    while idx < length:
        ch = source[idx]
        nxt = source[idx + 1] if idx + 1 < length else ""

        if in_single:
            result.append(ch)
            if ch == "\\" and nxt:
                result.append(nxt)
                idx += 2
                continue
            if ch == "'":
                in_single = False
            idx += 1
            continue
        if in_double:
            result.append(ch)
            if ch == "\\" and nxt:
                result.append(nxt)
                idx += 2
                continue
            if ch == '"':
                in_double = False
            idx += 1
            continue
        if in_template:
            result.append(ch)
            if ch == "\\" and nxt:
                result.append(nxt)
                idx += 2
                continue
            if ch == "`":
                in_template = False
            idx += 1
            continue

        if ch == "/" and nxt == "/":
            while idx < length and source[idx] != "\n":
                result.append(" ")
                idx += 1
            continue
        if ch == "/" and nxt == "*":
            result.append("  ")
            idx += 2
            while idx < length:
                if source[idx] == "*" and idx + 1 < length and source[idx + 1] == "/":
                    result.append("  ")
                    idx += 2
                    break
                result.append("\n" if source[idx] == "\n" else " ")
                idx += 1
            continue

        if ch == "'":
            in_single = True
        elif ch == '"':
            in_double = True
        elif ch == "`":
            in_template = True
        result.append(ch)
        idx += 1
    return "".join(result)


def _find_block_end(lines: list[str], start_idx: int) -> int:
    """Locate the 1-based ending line of a brace-delimited block."""
    depth = 0
    seen_open = False
    for idx in range(start_idx, len(lines)):
        line = lines[idx]
        for ch in line:
            if ch == "{":
                depth += 1
                seen_open = True
            elif ch == "}":
                depth -= 1
                if seen_open and depth <= 0:
                    return idx + 1
    return start_idx + 1


def _parse_params(raw: str) -> tuple[str, ...]:
    items: list[str] = []
    for part in raw.split(","):
        cleaned = part.strip()
        if not cleaned:
            continue
        name = cleaned.split(":")[0].split("=")[0].strip()
        if name:
            items.append(name)
    return tuple(items)


def _line_of_offset(source: str, offset: int) -> int:
    return source.count("\n", 0, offset) + 1


def _estimate_complexity(body: str) -> int:
    return 1 + len(_COMPLEXITY_RE.findall(body))


class JSScanner:
    """``SourceScanner`` implementation for JavaScript and TypeScript files."""

    _LANGUAGES: frozenset[Language] = frozenset({Language.JAVASCRIPT, Language.TYPESCRIPT})

    @property
    def languages(self) -> frozenset[Language]:
        return self._LANGUAGES

    def supports(self, path: str | Path) -> bool:
        return Path(path).suffix.lower() in _JS_EXTENSIONS

    def scan_source(self, source: str, file_path: str) -> FileIndex:
        lang = detect_language(file_path)
        if lang is Language.UNKNOWN:
            lang = Language.JAVASCRIPT
        digest = content_hash(source)
        cleaned = _strip_comments_preserve_lines(source)
        lines = cleaned.splitlines()
        module_stem = Path(file_path).stem

        imports = self._extract_imports(cleaned)
        symbols = self._extract_symbols(cleaned, lines, file_path, module_stem, lang)
        calls = self._extract_calls(lines, symbols, file_path, module_stem)

        return FileIndex(
            path=file_path,
            language=lang,
            content_sha256=digest,
            line_count=len(lines),
            symbols=tuple(sorted(symbols, key=lambda s: (s.start_line, s.name))),
            imports=tuple(imports),
            calls=tuple(calls),
        )

    def _extract_imports(self, cleaned: str) -> list[ImportRecord]:
        records: list[ImportRecord] = []
        for match in _IMPORT_FROM_RE.finditer(cleaned):
            star_alias, braced, default_name, extra_braced, _, module = match.groups()
            names: list[str] = []
            if default_name:
                names.append(default_name)
            for block in (braced, extra_braced):
                if block:
                    for item in block.strip("{}").split(","):
                        token = item.strip().split(" as ")[0].strip()
                        if token:
                            names.append(token)
            alias = star_alias.split(" as ")[-1].strip() if star_alias else None
            records.append(
                ImportRecord(
                    module=module,
                    names=tuple(names),
                    alias=alias,
                    line=_line_of_offset(cleaned, match.start()),
                    is_relative=module.startswith("."),
                )
            )
        for match in _REQUIRE_RE.finditer(cleaned):
            module = match.group(1)
            records.append(
                ImportRecord(
                    module=module,
                    line=_line_of_offset(cleaned, match.start()),
                    is_relative=module.startswith("."),
                )
            )
        return records

    def _extract_symbols(
        self,
        cleaned: str,
        lines: list[str],
        file_path: str,
        module_stem: str,
        lang: Language,
    ) -> list[SymbolRecord]:
        symbols: list[SymbolRecord] = []
        seen_keys: set[tuple[str, int]] = set()

        for pattern, is_arrow in ((_FUNC_DECL_RE, False), (_ARROW_FUNC_RE, True)):
            for match in pattern.finditer(cleaned):
                name = match.group("name")
                start_line = _line_of_offset(cleaned, match.start())
                end_line = _find_block_end(lines, start_line - 1)
                body = "\n".join(lines[start_line - 1 : end_line])
                ret = match.group("ret").strip() if match.group("ret") else None
                params_raw = match.group("params").strip()
                prefix = "async " if match.group("async") else ""
                sig = (
                    f"{prefix}const {name} = ({params_raw}) =>"
                    if is_arrow
                    else f"{prefix}function {name}({params_raw})"
                )
                if ret:
                    sig += f": {ret}"
                key = (name, start_line)
                if key not in seen_keys:
                    seen_keys.add(key)
                    symbols.append(
                        SymbolRecord(
                            name=name,
                            qualified_name=f"{module_stem}.{name}",
                            kind=SymbolKind.FUNCTION,
                            file_path=file_path,
                            start_line=start_line,
                            end_line=end_line,
                            language=lang,
                            signature=sig,
                            parameters=_parse_params(params_raw),
                            return_type=ret,
                            is_async=bool(match.group("async")),
                            is_public=bool(match.group("export")) or not name.startswith("_"),
                            complexity=_estimate_complexity(body),
                        )
                    )

        for match in _INTERFACE_RE.finditer(cleaned):
            name = match.group("name")
            start_line = _line_of_offset(cleaned, match.start())
            end_line = _find_block_end(lines, start_line - 1)
            symbols.append(
                SymbolRecord(
                    name=name,
                    qualified_name=f"{module_stem}.{name}",
                    kind=SymbolKind.INTERFACE,
                    file_path=file_path,
                    start_line=start_line,
                    end_line=end_line,
                    language=lang,
                    signature=f"interface {name}",
                    is_public=bool(match.group("export")) or not name.startswith("_"),
                )
            )

        for match in _CLASS_RE.finditer(cleaned):
            name = match.group("name")
            start_line = _line_of_offset(cleaned, match.start())
            end_line = _find_block_end(lines, start_line - 1)
            symbols.append(
                SymbolRecord(
                    name=name,
                    qualified_name=f"{module_stem}.{name}",
                    kind=SymbolKind.CLASS,
                    file_path=file_path,
                    start_line=start_line,
                    end_line=end_line,
                    language=lang,
                    signature=f"class {name}",
                    is_public=bool(match.group("export")) or not name.startswith("_"),
                )
            )
            for idx in range(start_line, min(end_line, len(lines))):
                m = _METHOD_RE.match(lines[idx])
                if not m:
                    continue
                m_name = m.group("name")
                if m_name in _CONTROL_KEYWORDS:
                    continue
                m_start = idx + 1
                m_end = _find_block_end(lines, idx)
                m_body = "\n".join(lines[idx:m_end])
                m_ret = m.group("ret").strip() if m.group("ret") else None
                m_params = m.group("params").strip()
                prefix = "async " if m.group("async") else ""
                symbols.append(
                    SymbolRecord(
                        name=m_name,
                        qualified_name=f"{module_stem}.{name}.{m_name}",
                        kind=SymbolKind.METHOD,
                        file_path=file_path,
                        start_line=m_start,
                        end_line=m_end,
                        language=lang,
                        signature=f"{prefix}{m_name}({m_params})" + (f": {m_ret}" if m_ret else ""),
                        parameters=_parse_params(m_params),
                        return_type=m_ret,
                        parent=name,
                        is_async=bool(m.group("async")),
                        is_public=not m_name.startswith("_"),
                        complexity=_estimate_complexity(m_body),
                    )
                )

        return symbols

    def _extract_calls(
        self,
        lines: list[str],
        symbols: list[SymbolRecord],
        file_path: str,
        module_stem: str,
    ) -> list[CallSite]:
        calls: list[CallSite] = []
        for idx, line in enumerate(lines):
            lineno = idx + 1
            enclosing = [s for s in symbols if s.contains_line(lineno)]
            caller = (
                min(enclosing, key=lambda s: s.line_count).qualified_name
                if enclosing
                else module_stem
            )
            for match in _CALL_RE.finditer(line):
                callee = match.group(1)
                head = callee.split(".")[0]
                if head in _CONTROL_KEYWORDS or callee in _CONTROL_KEYWORDS:
                    continue
                if f"function {callee}" in line or f"class {callee}" in line:
                    continue
                calls.append(CallSite(caller=caller, callee=callee, file_path=file_path, line=lineno))
        return calls


__all__ = ["JSScanner"]
