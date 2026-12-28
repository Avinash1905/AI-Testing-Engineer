import React, { useState } from "react";
import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

interface FileCoverage {
  path: string;
  linePct: number;
  missedLines: number;
}

interface CoverageViewProps {
  files: FileCoverage[];
  threshold: number;
}

function CoverageViewFixture({ files, threshold }: CoverageViewProps) {
  const [onlyBelow, setOnlyBelow] = useState(false);
  const visible = onlyBelow ? files.filter((f) => f.linePct < threshold) : files;

  return (
    <section aria-label="Coverage Report">
      <h2>Coverage Breakdown</h2>
      <label>
        <input
          type="checkbox"
          checked={onlyBelow}
          onChange={(e) => setOnlyBelow(e.target.checked)}
        />
        Show only below {threshold}%
      </label>
      {visible.length === 0 ? (
        <p data-testid="empty-state">All files meet the coverage threshold.</p>
      ) : (
        <table>
          <thead>
            <tr>
              <th>File</th>
              <th>Coverage</th>
              <th>Missed</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {visible.map((file) => {
              const passing = file.linePct >= threshold;
              return (
                <tr key={file.path} data-testid={`row-${file.path}`}>
                  <td>{file.path}</td>
                  <td>{file.linePct.toFixed(1)}%</td>
                  <td>{file.missedLines}</td>
                  <td>{passing ? "Pass" : "Below"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </section>
  );
}

describe("CoverageView", () => {
  const files: FileCoverage[] = [
    { path: "src/auth.py", linePct: 92.5, missedLines: 6 },
    { path: "src/billing.py", linePct: 68.0, missedLines: 24 },
    { path: "src/parser.py", linePct: 80.0, missedLines: 10 },
  ];

  it("renders all files with pass and below threshold statuses", () => {
    render(<CoverageViewFixture files={files} threshold={80} />);

    expect(screen.getByTestId("row-src/auth.py").textContent).toContain("Pass");
    expect(screen.getByTestId("row-src/parser.py").textContent).toContain("Pass");
    expect(screen.getByTestId("row-src/billing.py").textContent).toContain("Below");
  });

  it("filters rows to files strictly below the threshold", () => {
    render(<CoverageViewFixture files={files} threshold={80} />);

    fireEvent.click(screen.getByLabelText("Show only below 80%"));
    expect(screen.queryByTestId("row-src/auth.py")).toBeNull();
    expect(screen.queryByTestId("row-src/parser.py")).toBeNull();
    expect(screen.getByTestId("row-src/billing.py")).toBeTruthy();
  });

  it("shows empty state when all files meet threshold and filter is active", () => {
    render(<CoverageViewFixture files={[files[0]]} threshold={80} />);

    fireEvent.click(screen.getByLabelText("Show only below 80%"));
    expect(screen.getByTestId("empty-state").textContent).toContain(
      "All files meet the coverage threshold",
    );
  });
});
