"""Smoke tests for package entrypoint and CLI wiring."""

from __future__ import annotations

import importlib

from aite.cli import build_parser, main


def test_package_importable() -> None:
    module = importlib.import_module("aite")
    assert module is not None


def test_cli_parser_subcommands() -> None:
    parser = build_parser()
    for subcmd in ("scan", "generate", "run", "eval", "serve"):
        parsed = parser.parse_args([subcmd])
        assert parsed.command == subcmd


def test_cli_scan_and_generate_smoke(sample_repo, capsys) -> None:
    rc_scan = main(["scan", str(sample_repo)])
    assert rc_scan == 0
    out_scan = capsys.readouterr().out
    assert "scan-" in out_scan

    rc_gen = main(["generate", str(sample_repo), "--target", "Calculator.add"])
    assert rc_gen == 0
    out_gen = capsys.readouterr().out
    assert "gen-" in out_gen
