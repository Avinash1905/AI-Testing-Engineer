# Contributing to AI-Testing-Engineer (`aite`)

## Workflow

1. Create a focused branch (`feat/...`, `fix/...`, `test/...`, `docs/...`, or `chore/...`).
2. Keep changes minimal, typed, and well-tested.
3. Guard optional third-party imports cleanly so stdlib-only environments continue to pass.

## Running Checks

```bash
PYTHONPATH=src pytest -q
cd frontend && npm test
```

## Pull Request Conventions

- Use Conventional Commit titles (`feat(scope): ...`, `test(scope): ...`, `docs: ...`).
- Include a concise **Summary** and bulleted **Changes** section in the PR description.
