# AI Testing Engineer

A modular, automated software testing platform featuring AST code discovery, AI-assisted unit/property/contract test generation, mutation testing, parallel & selective test execution, flake detection, mocking sandboxes, root-cause failure analysis, CI/CD integrations, and a web console.

## Module Layout

| Directory | Responsibility |
| --- | --- |
| `src/aite/core/` | Config, exceptions, domain models, logging, telemetry, registry, resilience, cache, utils |
| `src/aite/discovery/` | AST scanner, symbol extractors, call graph, diff scope, coverage gap finder |
| `src/aite/generation/` | Prompt registry, unit/edge/property/fuzz/contract/integration generators, fixtures |
| `src/aite/assertions/` | Schema checks, invariants, BVA, pairwise, mutation engine, assertion strength |
| `src/aite/execution/` | Runner pool, sharding, flake detector, quarantine, selective runner, CI matrix |
| `src/aite/mocking/` | Mocks, HTTP stubs, DB sandbox, clock freezer, VCR cassettes, synthetic data |
| `src/aite/analysis/` | Stack traces, failure clustering, root cause, coverage diffs, test smells, repair |
| `src/aite/integrations/` | JUnit XML, GitHub PR reporter, Slack, Jira, OpenAPI/GraphQL, webhooks |
| `src/aite/api/` & `eval/` | FastAPI app/routes, SDK client, CLI, generation eval & benchmarks |
| `frontend/src/` | TypeScript types, API client, React console & Vitest component tests |
| `tests/` | Unit, integration, contract, and smoke test suites |
| `infra/` & `.github/` | Dockerfile, Compose, K8s, Helm, SQL schemas & CI/CD workflows |

## Quick Start

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

## License

MIT
