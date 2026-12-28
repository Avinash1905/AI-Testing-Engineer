# API Guide

The HTTP API is served on port `8000` by default via `python -m aite.cli serve`.

## System Endpoints

- `GET /health` — Service liveness, version, uptime, and `fastapi_available` flag.
- `GET /ready` — Readiness probe payload.

## Discovery & Generation (`/api/v1`)

- `POST /api/v1/scan` — Body: `{"repo_path": "."}` → returns discovered AST units and `scan_id`.
- `GET /api/v1/scans/{scan_id}` — Fetch a stored scan result.
- `POST /api/v1/generate` — Body: `{"repo_path": ".", "targets": ["auth.validate_token"], "framework": "pytest", "include_edge_cases": true}` → returns generated tests and estimated mutation score.
- `GET /api/v1/generations/{generation_id}` — Fetch a stored generation result.

## Execution & Reporting (`/api/v1`)

- `POST /api/v1/runs` — Execute/record a sharded test run (`repo_path`, `command`, `shards`, `retries`).
- `GET /api/v1/runs?limit=20` — List recent runs (newest first).
- `GET /api/v1/runs/{run_id}` — Fetch run details and failure clusters.
- `GET /api/v1/coverage/{run_id}` — Fetch per-module line and branch coverage.
- `GET /api/v1/flaky` — List tracked flaky tests and quarantine state.
- `POST /api/v1/repair` — Generate a patch diff and rationale for a failing test.

## Python SDK

```python
from aite.api.client import AiteClient

client = AiteClient("http://127.0.0.1:8000")
print(client.health())
```
