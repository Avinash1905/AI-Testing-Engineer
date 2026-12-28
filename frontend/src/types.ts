export interface DiscoveredUnit {
  name: string;
  kind: string;
  file_path: string;
  line: number;
  complexity: number;
  covered: boolean;
}

export interface ScanResponse {
  scan_id: string;
  repo_path: string;
  files_scanned: number;
  units: DiscoveredUnit[];
  coverage_estimate: number;
}

export interface GeneratedTestCase {
  test_id: string;
  target: string;
  file_path: string;
  framework: string;
  code: string;
  tags: string[];
}

export interface GenerateResponse {
  generation_id: string;
  framework: string;
  tests: GeneratedTestCase[];
  estimated_mutation_score: number;
}

export interface TestFailure {
  test_name: string;
  error_type: string;
  message: string;
  cluster_id: string;
  suggested_fix?: string | null;
}

export interface RunSummary {
  run_id: string;
  status: string;
  total: number;
  passed: number;
  failed: number;
  flaky: number;
  duration_ms: number;
  coverage_pct: number;
  failures: TestFailure[];
}

export interface CoverageModule {
  module: string;
  line_coverage: number;
  branch_coverage: number;
  uncovered_lines: number[];
}

export interface CoverageReport {
  run_id: string;
  overall_line_pct: number;
  overall_branch_pct: number;
  modules: CoverageModule[];
}

export interface FlakyTestEntry {
  test_name: string;
  flake_rate: number;
  runs_observed: number;
  last_seen: string;
  quarantined: boolean;
}

export interface RepairSuggestion {
  repair_id: string;
  run_id: string;
  test_name: string;
  confidence: number;
  patch_diff: string;
  rationale: string;
}
