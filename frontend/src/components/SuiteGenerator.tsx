import React, { useState } from "react";
import type { GenerateResponse } from "../types";

export interface SuiteGeneratorProps {
  onGenerate?: (payload: {
    repo_path: string;
    targets: string[];
    framework: "pytest" | "vitest";
    include_edge_cases: boolean;
  }) => Promise<GenerateResponse | void>;
}

export const SuiteGenerator: React.FC<SuiteGeneratorProps> = ({ onGenerate }) => {
  const [repoPath, setRepoPath] = useState(".");
  const [targetsInput, setTargetsInput] = useState("auth.validate_token");
  const [framework, setFramework] = useState<"pytest" | "vitest">("pytest");
  const [includeEdgeCases, setIncludeEdgeCases] = useState(true);
  const [result, setResult] = useState<GenerateResponse | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!onGenerate) {
      return;
    }
    setSubmitting(true);
    try {
      const targets = targetsInput
        .split(",")
        .map((t) => t.trim())
        .filter(Boolean);
      const generated = await onGenerate({
        repo_path: repoPath,
        targets,
        framework,
        include_edge_cases: includeEdgeCases,
      });
      if (generated) {
        setResult(generated);
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section aria-label="Suite Generator">
      <h2>Generate Test Suite</h2>
      <form onSubmit={handleSubmit}>
        <label>
          Repository Path
          <input value={repoPath} onChange={(e) => setRepoPath(e.target.value)} />
        </label>
        <label>
          Targets (comma-separated)
          <input value={targetsInput} onChange={(e) => setTargetsInput(e.target.value)} />
        </label>
        <label>
          Framework
          <select
            value={framework}
            onChange={(e) => setFramework(e.target.value as "pytest" | "vitest")}
          >
            <option value="pytest">pytest</option>
            <option value="vitest">vitest</option>
          </select>
        </label>
        <label>
          <input
            type="checkbox"
            checked={includeEdgeCases}
            onChange={(e) => setIncludeEdgeCases(e.target.checked)}
          />
          Include edge cases
        </label>
        <button type="submit" disabled={submitting}>
          {submitting ? "Generating..." : "Generate Tests"}
        </button>
      </form>
      {result && (
        <div>
          <p>
            Generated {result.tests.length} test(s) — Est. mutation score:{" "}
            {result.estimated_mutation_score.toFixed(1)}%
          </p>
          {result.tests.map((tc) => (
            <pre key={tc.test_id}>{tc.code}</pre>
          ))}
        </div>
      )}
    </section>
  );
};
