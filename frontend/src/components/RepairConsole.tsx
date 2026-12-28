import React from "react";
import type { RepairSuggestion } from "../types";

export interface RepairConsoleProps {
  suggestions: RepairSuggestion[];
  onApply?: (repairId: string) => void;
}

export const RepairConsole: React.FC<RepairConsoleProps> = ({ suggestions, onApply }) => {
  return (
    <section aria-label="Repair Console">
      <h2>Automated Repair Console</h2>
      {suggestions.length === 0 ? (
        <p>No repair suggestions pending.</p>
      ) : (
        <ul>
          {suggestions.map((item) => (
            <li key={item.repair_id}>
              <h3>
                {item.test_name} ({Math.round(item.confidence * 100)}% confidence)
              </h3>
              <p>{item.rationale}</p>
              <pre>{item.patch_diff}</pre>
              {onApply && (
                <button type="button" onClick={() => onApply(item.repair_id)}>
                  Apply Patch
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
};
