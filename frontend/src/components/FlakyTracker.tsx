import React from "react";
import type { FlakyTestEntry } from "../types";

export interface FlakyTrackerProps {
  entries: FlakyTestEntry[];
  onToggleQuarantine?: (testName: string) => void;
}

export const FlakyTracker: React.FC<FlakyTrackerProps> = ({ entries, onToggleQuarantine }) => {
  return (
    <section aria-label="Flaky Test Tracker">
      <h2>Flaky Test Tracker</h2>
      {entries.length === 0 ? (
        <p>No flaky tests detected.</p>
      ) : (
        <table>
          <thead>
            <tr>
              <th>Test</th>
              <th>Flake Rate</th>
              <th>Runs</th>
              <th>Status</th>
              {onToggleQuarantine && <th>Action</th>}
            </tr>
          </thead>
          <tbody>
            {entries.map((entry) => (
              <tr key={entry.test_name}>
                <td>{entry.test_name}</td>
                <td>{(entry.flake_rate * 100).toFixed(1)}%</td>
                <td>{entry.runs_observed}</td>
                <td>{entry.quarantined ? "Quarantined" : "Active"}</td>
                {onToggleQuarantine && (
                  <td>
                    <button type="button" onClick={() => onToggleQuarantine(entry.test_name)}>
                      {entry.quarantined ? "Restore" : "Quarantine"}
                    </button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
};
