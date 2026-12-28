import React, { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

interface RepairCandidate {
  id: string;
  testName: string;
  diagnosis: string;
  diffPreview: string;
  status: "patch_ready" | "applied" | "rejected";
}

interface RepairConsoleProps {
  candidates: RepairCandidate[];
  onApprove: (id: string) => void;
  onReject: (id: string) => void;
}

function RepairConsoleFixture({ candidates, onApprove, onReject }: RepairConsoleProps) {
  const [expandedId, setExpandedId] = useState<string | null>(null);

  if (candidates.length === 0) {
    return <p data-testid="no-repairs">No repair patches queued.</p>;
  }

  return (
    <section aria-label="Auto-Repair Console">
      <h2>Pending Repairs</h2>
      {candidates.map((item) => {
        const isPending = item.status === "patch_ready";
        const isExpanded = expandedId === item.id;
        return (
          <article key={item.id} data-testid={`repair-${item.id}`}>
            <h3>{item.testName}</h3>
            <p>{item.diagnosis}</p>
            <button
              type="button"
              onClick={() => setExpandedId(isExpanded ? null : item.id)}
            >
              {isExpanded ? "Hide Diff" : "View Diff"}
            </button>
            {isExpanded && <pre data-testid={`diff-${item.id}`}>{item.diffPreview}</pre>}
            <button type="button" disabled={!isPending} onClick={() => onApprove(item.id)}>
              Apply Patch
            </button>
            <button type="button" disabled={!isPending} onClick={() => onReject(item.id)}>
              Reject
            </button>
          </article>
        );
      })}
    </section>
  );
}

describe("RepairConsole", () => {
  const candidates: RepairCandidate[] = [
    {
      id: "rep-1",
      testName: "test_calculate_tax",
      diagnosis: "Expected 10.8 but fixture omitted rounding.",
      diffPreview: "- assert tax == 10.80\n+ assert round(tax, 2) == 10.80",
      status: "patch_ready",
    },
    {
      id: "rep-2",
      testName: "test_token_expiry",
      diagnosis: "Fixed clock drift.",
      diffPreview: "+ freeze_time('2026-01-01')",
      status: "applied",
    },
  ];

  it("renders empty state when queue is empty", () => {
    render(<RepairConsoleFixture candidates={[]} onApprove={vi.fn()} onReject={vi.fn()} />);
    expect(screen.getByTestId("no-repairs").textContent).toBe("No repair patches queued.");
  });

  it("toggles diff preview visibility", () => {
    render(
      <RepairConsoleFixture candidates={[candidates[0]]} onApprove={vi.fn()} onReject={vi.fn()} />,
    );

    expect(screen.queryByTestId("diff-rep-1")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "View Diff" }));
    expect(screen.getByTestId("diff-rep-1").textContent).toContain("round(tax, 2)");
    fireEvent.click(screen.getByRole("button", { name: "Hide Diff" }));
    expect(screen.queryByTestId("diff-rep-1")).toBeNull();
  });

  it("invokes approve and reject callbacks for pending patches", () => {
    const onApprove = vi.fn();
    const onReject = vi.fn();
    render(
      <RepairConsoleFixture candidates={[candidates[0]]} onApprove={onApprove} onReject={onReject} />,
    );

    fireEvent.click(screen.getByRole("button", { name: "Apply Patch" }));
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    expect(onApprove).toHaveBeenCalledWith("rep-1");
    expect(onReject).toHaveBeenCalledWith("rep-1");
  });

  it("disables action buttons for already applied patches", () => {
    render(
      <RepairConsoleFixture candidates={[candidates[1]]} onApprove={vi.fn()} onReject={vi.fn()} />,
    );

    expect((screen.getByRole("button", { name: "Apply Patch" }) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: "Reject" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
