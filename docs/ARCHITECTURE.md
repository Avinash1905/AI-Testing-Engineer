# Architecture

AI-Testing-Engineer (`aite`) is a modular test engineering platform structured around five stages:

1. **Discovery** — AST scanning of source trees (`src/aite/api/routes_generate.py`) to extract classes, functions, async handlers, and cyclomatic complexity.
2. **Generation** — Deterministic template/LLM-assisted synthesis targeting `pytest` and `vitest` suites with optional edge-case and property-based tags.
3. **Execution & Analysis** — Sharded run orchestration, coverage reporting, flaky flip-rate tracking, failure clustering, and repair diff generation (`src/aite/api/routes_runs.py`).
4. **Evaluation** — Composite scoring across syntax validity, assertion density, mutation score, coverage, and stability (`src/aite/eval/metrics.py`, `src/aite/eval/benchmark.py`).
5. **Interfaces** — FastAPI server with stdlib fallback (`src/aite/api/app.py`), Python SDK client (`src/aite/api/client.py`), CLI (`src/aite/cli.py`), and React + TypeScript console (`frontend/`).

## Design Principles

- **Zero hard runtime lock-in**: Optional dependencies (`fastapi`, `pydantic`, `httpx`, `uvicorn`) are guarded behind `try/except ImportError` blocks with clean stdlib fallbacks.
- **Typed contracts**: Request/response schemas share uniform `dump_model()` / `load_model()` serialization.
- **Deterministic core**: Benchmark cases, IDs, and patch previews remain reproducible across CI runs.
