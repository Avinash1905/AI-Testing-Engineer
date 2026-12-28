"""Command-line interface for AI-Testing-Engineer (`aite`)."""

from __future__ import annotations

import argparse
import json
import sys
from typing import List, Optional

from aite.api.app import run_server
from aite.api.routes_generate import generate_test_suite, scan_repository
from aite.api.routes_runs import execute_run
from aite.api.schemas import GenerateRequest, RunRequest, ScanRequest


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="aite",
        description="AI-Testing-Engineer: automated discovery, generation, execution, and evaluation.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    scan_p = sub.add_parser("scan", help="Scan a repository for testable units")
    scan_p.add_argument("repo_path", nargs="?", default=".", help="Path to repository")

    gen_p = sub.add_parser("generate", help="Generate tests for target symbols")
    gen_p.add_argument("repo_path", nargs="?", default=".", help="Path to repository")
    gen_p.add_argument("--framework", choices=["pytest", "vitest"], default="pytest")
    gen_p.add_argument("--target", action="append", dest="targets", default=[])
    gen_p.add_argument("--max-tests", type=int, default=5)
    gen_p.add_argument("--no-edge-cases", action="store_true")

    run_p = sub.add_parser("run", help="Execute a sharded test run")
    run_p.add_argument("repo_path", nargs="?", default=".", help="Path to repository")
    run_p.add_argument("--cmd", default="pytest", help="Test command to run")
    run_p.add_argument("--shards", type=int, default=1)
    run_p.add_argument("--retries", type=int, default=1)

    eval_p = sub.add_parser("eval", help="Run the synthetic generation quality benchmark")
    eval_p.add_argument("--samples", type=int, default=5)

    serve_p = sub.add_parser("serve", help="Start the FastAPI HTTP server")
    serve_p.add_argument("--host", default="127.0.0.1")
    serve_p.add_argument("--port", type=int, default=8000)
    serve_p.add_argument("--reload", action="store_true")

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "scan":
        result = scan_repository(ScanRequest(repo_path=args.repo_path))
        print(json.dumps(result, indent=2))
        return 0

    if args.command == "generate":
        result = generate_test_suite(
            GenerateRequest(
                repo_path=args.repo_path,
                framework=args.framework,
                targets=args.targets,
                include_edge_cases=not args.no_edge_cases,
                max_tests_per_target=args.max_tests,
            )
        )
        print(json.dumps(result, indent=2))
        return 0

    if args.command == "run":
        result = execute_run(
            RunRequest(
                repo_path=args.repo_path,
                command=args.cmd,
                shards=args.shards,
                retries=args.retries,
            )
        )
        print(json.dumps(result, indent=2))
        return 0 if result.get("failed", 0) == 0 else 1

    if args.command == "eval":
        try:
            from aite.eval.benchmark import run_synthetic_benchmark

            report = run_synthetic_benchmark(num_samples=args.samples)
            print(json.dumps(report, indent=2))
            return 0
        except ImportError:
            print("Evaluation module is not installed.", file=sys.stderr)
            return 2

    if args.command == "serve":
        run_server(host=args.host, port=args.port, reload=args.reload)
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
