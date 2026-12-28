import React from "react";
import type { CoverageReport } from "../types";

export interface CoverageViewProps {
  report: CoverageReport | null;
}

export const CoverageView: React.FC<CoverageViewProps> = ({ report }) => {
  if (!report) {
    return (
      <section aria-label="Coverage Report">
        <h2>Coverage Report</h2>
        <p>Select a completed run to inspect line and branch coverage.</p>
      </section>
    );
  }

  return (
    <section aria-label="Coverage Report">
      <h2>Coverage Report — {report.run_id}</h2>
      <p>
        Line: <strong>{report.overall_line_pct.toFixed(1)}%</strong> | Branch:{" "}
        <strong>{report.overall_branch_pct.toFixed(1)}%</strong>
      </p>
      <table>
        <thead>
          <tr>
            <th>Module</th>
            <th>Line %</th>
            <th>Branch %</th>
            <th>Uncovered Lines</th>
          </tr>
        </thead>
        <tbody>
          {report.modules.map((mod) => (
            <tr key={mod.module}>
              <td>{mod.module}</td>
              <td>{mod.line_coverage.toFixed(1)}%</td>
              <td>{mod.branch_coverage.toFixed(1)}%</td>
              <td>{mod.uncovered_lines.length > 0 ? mod.uncovered_lines.join(", ") : "None"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
};
