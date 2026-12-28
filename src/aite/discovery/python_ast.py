"""Python AST scanner extracting symbols, signatures, imports, and call sites."""

from __future__ import annotations

import ast
from pathlib import Path

from aite.core.cache import content_hash
from aite.discovery.base import (
    CallSite,
    FileIndex,
    ImportRecord,
    Language,
    SymbolKind,
    SymbolRecord,
)

_BRANCH_NODES = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.ExceptHandler,
    ast.With,
    ast.AsyncWith,
    ast.IfExp,
    ast.Assert,
    ast.comprehension,
)


def _unparse_safe(node: ast.AST | None) -> str | None:
    if node is None:
        return None
    try:
        return ast.unparse(node)
    except Exception:
        return None


def _estimate_complexity(node: ast.AST) -> int:
    """Compute approximate McCabe cyclomatic complexity for a function or method."""
    score = 1
    for child in ast.walk(node):
        if isinstance(child, _BRANCH_NODES):
            score += 1
        elif isinstance(child, ast.BoolOp):
            score += max(0, len(child.values) - 1)
    return score


def _format_arguments(args: ast.arguments) -> tuple[str, tuple[str, ...]]:
    parts: list[str] = []
    names: list[str] = []

    positional = list(args.posonlyargs) + list(args.args)
    defaults_offset = len(positional) - len(args.defaults)
    for idx, arg in enumerate(positional):
        names.append(arg.arg)
        piece = arg.arg
        if arg.annotation is not None:
            piece += f": {_unparse_safe(arg.annotation) or 'Any'}"
        if idx >= defaults_offset:
            default_expr = _unparse_safe(args.defaults[idx - defaults_offset]) or "..."
            piece += f" = {default_expr}"
        parts.append(piece)
        if args.posonlyargs and idx == len(args.posonlyargs) - 1:
            parts.append("/")

    if args.vararg is not None:
        names.append(f"*{args.vararg.arg}")
        piece = f"*{args.vararg.arg}"
        if args.vararg.annotation is not None:
            piece += f": {_unparse_safe(args.vararg.annotation) or 'Any'}"
        parts.append(piece)
    elif args.kwonlyargs:
        parts.append("*")

    for idx, arg in enumerate(args.kwonlyargs):
        names.append(arg.arg)
        piece = arg.arg
        if arg.annotation is not None:
            piece += f": {_unparse_safe(arg.annotation) or 'Any'}"
        default = args.kw_defaults[idx]
        if default is not None:
            piece += f" = {_unparse_safe(default) or '...'}"
        parts.append(piece)

    if args.kwarg is not None:
        names.append(f"**{args.kwarg.arg}")
        piece = f"**{args.kwarg.arg}"
        if args.kwarg.annotation is not None:
            piece += f": {_unparse_safe(args.kwarg.annotation) or 'Any'}"
        parts.append(piece)

    return ", ".join(parts), tuple(names)


def _callee_name(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return _unparse_safe(node)
    return None


class _PythonIndexVisitor(ast.NodeVisitor):
    def __init__(self, file_path: str, module_name: str) -> None:
        self.file_path = file_path
        self.module_name = module_name
        self.scope: list[str] = []
        self.symbols: list[SymbolRecord] = []
        self.imports: list[ImportRecord] = []
        self.calls: list[CallSite] = []

    def _current_qualified(self, name: str) -> str:
        prefix = ".".join([self.module_name, *self.scope]) if self.module_name else ".".join(self.scope)
        return f"{prefix}.{name}" if prefix else name

    def _current_caller(self) -> str:
        if not self.scope:
            return self.module_name or "<module>"
        return ".".join([self.module_name, *self.scope]) if self.module_name else ".".join(self.scope)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            self.imports.append(
                ImportRecord(
                    module=alias.name,
                    alias=alias.asname,
                    line=node.lineno,
                )
            )

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        names = tuple(alias.name for alias in node.names)
        self.imports.append(
            ImportRecord(
                module=node.module or "",
                names=names,
                line=node.lineno,
                is_relative=node.level > 0,
                level=node.level,
            )
        )

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        decorators = tuple(_unparse_safe(d) or "" for d in node.decorator_list)
        bases = [b for b in (_unparse_safe(base) for base in node.bases) if b]
        signature = f"class {node.name}({', '.join(bases)})" if bases else f"class {node.name}"
        self.symbols.append(
            SymbolRecord(
                name=node.name,
                qualified_name=self._current_qualified(node.name),
                kind=SymbolKind.CLASS,
                file_path=self.file_path,
                start_line=node.lineno,
                end_line=node.end_lineno or node.lineno,
                language=Language.PYTHON,
                signature=signature,
                docstring=ast.get_docstring(node) or "",
                decorators=decorators,
                parent=".".join(self.scope) if self.scope else None,
                is_public=not node.name.startswith("_"),
                complexity=1,
            )
        )
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    def _handle_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        arg_sig, param_names = _format_arguments(node.args)
        ret = _unparse_safe(node.returns)
        prefix = "async def " if isinstance(node, ast.AsyncFunctionDef) else "def "
        signature = f"{prefix}{node.name}({arg_sig})" + (f" -> {ret}" if ret else "")
        decorators = tuple(_unparse_safe(d) or "" for d in node.decorator_list)
        is_method = bool(self.scope)
        is_public = not node.name.startswith("_") or (
            node.name.startswith("__") and node.name.endswith("__")
        )
        self.symbols.append(
            SymbolRecord(
                name=node.name,
                qualified_name=self._current_qualified(node.name),
                kind=SymbolKind.METHOD if is_method else SymbolKind.FUNCTION,
                file_path=self.file_path,
                start_line=node.lineno,
                end_line=node.end_lineno or node.lineno,
                language=Language.PYTHON,
                signature=signature,
                docstring=ast.get_docstring(node) or "",
                parameters=param_names,
                return_type=ret,
                decorators=decorators,
                parent=".".join(self.scope) if self.scope else None,
                is_async=isinstance(node, ast.AsyncFunctionDef),
                is_public=is_public,
                complexity=_estimate_complexity(node),
            )
        )
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._handle_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._handle_function(node)

    def visit_Call(self, node: ast.Call) -> None:
        callee = _callee_name(node.func)
        if callee:
            self.calls.append(
                CallSite(
                    caller=self._current_caller(),
                    callee=callee,
                    file_path=self.file_path,
                    line=node.lineno,
                )
            )
        self.generic_visit(node)


def _module_name_from_path(file_path: str) -> str:
    clean = file_path.replace("\\", "/")
    if clean.startswith("src/"):
        clean = clean[4:]
    p = Path(clean)
    parts = list(p.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


class PythonASTScanner:
    """``SourceScanner`` implementation backed by Python's stdlib ``ast`` module."""

    _LANGUAGES: frozenset[Language] = frozenset({Language.PYTHON})
    _EXTENSIONS: frozenset[str] = frozenset({".py", ".pyi"})

    @property
    def languages(self) -> frozenset[Language]:
        return self._LANGUAGES

    def supports(self, path: str | Path) -> bool:
        return Path(path).suffix.lower() in self._EXTENSIONS

    def scan_source(self, source: str, file_path: str) -> FileIndex:
        digest = content_hash(source)
        line_count = len(source.splitlines())
        try:
            tree = ast.parse(source, filename=file_path)
        except SyntaxError as exc:
            return FileIndex(
                path=file_path,
                language=Language.PYTHON,
                content_sha256=digest,
                line_count=line_count,
                parse_errors=(f"SyntaxError at line {exc.lineno}: {exc.msg}",),
            )

        visitor = _PythonIndexVisitor(
            file_path=file_path,
            module_name=_module_name_from_path(file_path),
        )
        visitor.visit(tree)
        return FileIndex(
            path=file_path,
            language=Language.PYTHON,
            content_sha256=digest,
            line_count=line_count,
            symbols=tuple(visitor.symbols),
            imports=tuple(visitor.imports),
            calls=tuple(visitor.calls),
        )


__all__ = ["PythonASTScanner"]
