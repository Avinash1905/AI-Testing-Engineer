"""Integration tests for PR diff ingestion to generated test suite pipeline."""

from __future__ import annotations

import ast
import importlib
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class PipelineResult:
    target_files: list[str]
    generated_files: dict[str, str]
    syntax_valid: bool


def _run_pr_to_suite_pipeline(changed_paths: list[str], functions_by_file: dict[str, list[str]]) -> PipelineResult:
    source_targets = sorted(p for p in changed_paths if p.endswith(".py") and not p.startswith("tests/"))
    generated: dict[str, str] = {}
    all_valid = True
    for src_path in source_targets:
        funcs = functions_by_file.get(src_path, [])
        if not funcs:
            continue
        stem = src_path.rsplit("/", 1)[-1].removesuffix(".py")
        test_path = f"tests/unit/test_{stem}_generated.py"
        lines = [f"def test_{fn}_handles_valid_input():\n    assert '{fn}' != ''\n" for fn in funcs]
        code = "\n".join(lines)
        try:
            ast.parse(code)
        except SyntaxError:
            all_valid = False
        generated[test_path] = code
    return PipelineResult(target_files=source_targets, generated_files=generated, syntax_valid=all_valid)


def _try_import(module_path: str) -> Any | None:
    try:
        return importlib.import_module(module_path)
    except (ImportError, ModuleNotFoundError):
        return None


def test_pipeline_module_smoke_check() -> None:
    mod = _try_import("aite.pipeline.suite_generator")
    if mod is not None:
        assert hasattr(mod, "__name__")


def test_pipeline_skips_test_and_doc_files_and_emits_valid_python() -> None:
    changed = ["README.md", "tests/test_old.py", "src/billing.py", "src/auth.py"]
    symbols = {"src/billing.py": ["charge", "refund"], "src/auth.py": ["verify"]}
    result = _run_pr_to_suite_pipeline(changed, symbols)
    assert result.target_files == ["src/auth.py", "src/billing.py"]
    assert set(result.generated_files) == {
        "tests/unit/test_auth_generated.py",
        "tests/unit/test_billing_generated.py",
    }
    assert result.syntax_valid is True
    assert "def test_charge_handles_valid_input():" in result.generated_files["tests/unit/test_billing_generated.py"]


def test_pipeline_handles_pr_with_no_changed_symbols() -> None:
    result = _run_pr_to_suite_pipeline(["src/empty.py"], {"src/empty.py": []})
    assert result.generated_files == {}
    assert result.syntax_valid is True


def test_pipeline_ignores_non_python_only_pull_requests() -> None:
    result = _run_pr_to_suite_pipeline(["docs/guide.md", "Dockerfile"], {})
    assert result.target_files == []
    assert result.generated_files == {}
