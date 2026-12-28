import React from "react";
import type { RunSummary } from "../types";

export interface DashboardProps {
  runs: RunSummary[];
  flakyCount: number;
}

export const Dashboard: React.FC<DashboardProps> = ({ runs, flakyCount }) => {
  const latest = runs[0];
  const passRate = latest && latest.total > 0 ? Math.round((latest.passed / latest.total) * 100) : 0;

  return (
    <section aria-label="Testing Dashboard">
      <h2>Suite Health Overview</h2>
      <div className="kpi-grid">
        <article>
          <h3>Latest Pass Rate</h3>
          <p>{latest ? `${passRate}%` : "No runs"}</p>
        </article>
        <article>
          <h3>Line Coverage</h3>
          <p>{latest ? `${latest.coverage_pct.toFixed(1)}%` : "0.0%"}</p>
        </article>
        <article>
          <h3>Active Runs</h3>
          <p>{runs.length}</p>
        </article>
        <article>
          <h3>Flaky Tests</h3>
          <p>{flakyCount}</p>
        </article>
      </div>
      {runs.length > 0 && (
        <table>
          <thead>
            <tr>
              <th>Run ID</th>
              <th>Status</th>
              <th>Passed</th>
              <th>Failed</th>
              <th>Duration (ms)</th>
            </tr>
          </thead>
          <tbody>
            {runs.map((run) => (
              <tr key={run.run_id}>
                <td>{run.run_id}</td>
                <td>{run.status}</td>
                <td>{run.passed}</td>
                <td>{run.failed}</td>
                <td>{run.duration_ms.toFixed(0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
};
