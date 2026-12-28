import React, { useState } from "react";
import { CoverageView } from "./components/CoverageView";
import { Dashboard } from "./components/Dashboard";
import { FlakyTracker } from "./components/FlakyTracker";
import { RepairConsole } from "./components/RepairConsole";
import { SuiteGenerator } from "./components/SuiteGenerator";
import type { CoverageReport, FlakyTestEntry, RepairSuggestion, RunSummary } from "./types";

type ActiveTab = "dashboard" | "coverage" | "flaky" | "generate" | "repair";

const DEFAULT_RUNS: RunSummary[] = [
  {
    run_id: "run-demo-001",
    status: "completed",
    total: 48,
    passed: 47,
    failed: 1,
    flaky: 1,
    duration_ms: 1420,
    coverage_pct: 86.4,
    failures: [],
  },
];

const DEFAULT_COVERAGE: CoverageReport = {
  run_id: "run-demo-001",
  overall_line_pct: 86.4,
  overall_branch_pct: 81.3,
  modules: [
    { module: "aite.api.app", line_coverage: 91.2, branch_coverage: 85.0, uncovered_lines: [118] },
    { module: "aite.eval.metrics", line_coverage: 84.0, branch_coverage: 78.9, uncovered_lines: [63, 71] },
  ],
};

const DEFAULT_FLAKY: FlakyTestEntry[] = [
  {
    test_name: "tests/test_execution.py::test_timeout_retry",
    flake_rate: 0.14,
    runs_observed: 42,
    last_seen: "2026-12-27T18:30:00Z",
    quarantined: false,
  },
];

export interface AppProps {
  initialRuns?: RunSummary[];
  initialCoverage?: CoverageReport | null;
  initialFlaky?: FlakyTestEntry[];
  initialRepairs?: RepairSuggestion[];
}

export const App: React.FC<AppProps> = ({
  initialRuns = DEFAULT_RUNS,
  initialCoverage = DEFAULT_COVERAGE,
  initialFlaky = DEFAULT_FLAKY,
  initialRepairs = [],
}) => {
  const [activeTab, setActiveTab] = useState<ActiveTab>("dashboard");
  const [flaky, setFlaky] = useState<FlakyTestEntry[]>(initialFlaky);

  const toggleQuarantine = (testName: string) => {
    setFlaky((prev) =>
      prev.map((entry) =>
        entry.test_name === testName ? { ...entry, quarantined: !entry.quarantined } : entry
      )
    );
  };

  return (
    <main>
      <header>
        <h1>AI-Testing-Engineer Console</h1>
        <nav aria-label="Primary Navigation">
          <button type="button" onClick={() => setActiveTab("dashboard")}>
            Dashboard
          </button>
          <button type="button" onClick={() => setActiveTab("coverage")}>
            Coverage
          </button>
          <button type="button" onClick={() => setActiveTab("flaky")}>
            Flaky
          </button>
          <button type="button" onClick={() => setActiveTab("generate")}>
            Generator
          </button>
          <button type="button" onClick={() => setActiveTab("repair")}>
            Repair
          </button>
        </nav>
      </header>
      {activeTab === "dashboard" && <Dashboard runs={initialRuns} flakyCount={flaky.length} />}
      {activeTab === "coverage" && <CoverageView report={initialCoverage} />}
      {activeTab === "flaky" && (
        <FlakyTracker entries={flaky} onToggleQuarantine={toggleQuarantine} />
      )}
      {activeTab === "generate" && <SuiteGenerator />}
      {activeTab === "repair" && <RepairConsole suggestions={initialRepairs} />}
    </main>
  );
};

export default App;
