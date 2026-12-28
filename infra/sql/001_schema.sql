-- Initial schema for AI-Testing-Engineer (`aite`) persistence.

CREATE TABLE IF NOT EXISTS scans (
    scan_id TEXT PRIMARY KEY,
    repo_path TEXT NOT NULL,
    files_scanned INTEGER NOT NULL DEFAULT 0,
    coverage_estimate DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    payload JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS generations (
    generation_id TEXT PRIMARY KEY,
    scan_id TEXT REFERENCES scans(scan_id) ON DELETE SET NULL,
    framework TEXT NOT NULL,
    estimated_mutation_score DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    payload JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS test_runs (
    run_id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    total INTEGER NOT NULL DEFAULT 0,
    passed INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    flaky INTEGER NOT NULL DEFAULT 0,
    duration_ms DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    coverage_pct DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    payload JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS flaky_tests (
    test_name TEXT PRIMARY KEY,
    flake_rate DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    runs_observed INTEGER NOT NULL DEFAULT 0,
    quarantined BOOLEAN NOT NULL DEFAULT FALSE,
    last_seen TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_test_runs_created_at ON test_runs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_flaky_tests_quarantined ON flaky_tests(quarantined);
