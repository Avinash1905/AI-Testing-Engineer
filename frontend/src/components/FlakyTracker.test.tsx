import React, { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

interface FlakyItem {
  id: string;
  flakeRate: number;
  quarantined: boolean;
}

interface FlakyTrackerProps {
  items: FlakyItem[];
  onToggleQuarantine: (testId: string, nextState: boolean) => void;
}

function FlakyTrackerFixture({ items, onToggleQuarantine }: FlakyTrackerProps) {
  const [query, setQuery] = useState("");
  const filtered = items.filter((item) =>
    item.id.toLowerCase().includes(query.trim().toLowerCase()),
  );

  return (
    <section aria-label="Flaky Test Tracker">
      <h2>Flaky Tests</h2>
      <input
        aria-label="Search flaky tests"
        type="search"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="Filter by test id"
      />
      {filtered.length === 0 ? (
        <p>No flaky tests match your filter.</p>
      ) : (
        <ul>
          {filtered.map((item) => (
            <li key={item.id} data-testid={`flaky-${item.id}`}>
              <span>{item.id}</span>
              <span> ({Math.round(item.flakeRate * 100)}%)</span>
              <span> [{item.quarantined ? "Quarantined" : "Active"}]</span>
              <button
                type="button"
                onClick={() => onToggleQuarantine(item.id, !item.quarantined)}
              >
                {item.quarantined ? "Release" : "Quarantine"}
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

describe("FlakyTracker", () => {
  const items: FlakyItem[] = [
    { id: "test_sso_login", flakeRate: 0.4, quarantined: false },
    { id: "test_ws_reconnect", flakeRate: 0.75, quarantined: true },
  ];

  it("renders flake rates and quarantine status badges", () => {
    render(<FlakyTrackerFixture items={items} onToggleQuarantine={vi.fn()} />);

    expect(screen.getByTestId("flaky-test_sso_login").textContent).toContain("40%");
    expect(screen.getByTestId("flaky-test_sso_login").textContent).toContain("Active");
    expect(screen.getByTestId("flaky-test_ws_reconnect").textContent).toContain("75%");
    expect(screen.getByTestId("flaky-test_ws_reconnect").textContent).toContain("Quarantined");
  });

  it("filters flaky tests by case-insensitive search query", () => {
    render(<FlakyTrackerFixture items={items} onToggleQuarantine={vi.fn()} />);

    fireEvent.change(screen.getByLabelText("Search flaky tests"), {
      target: { value: "RECONNECT" },
    });
    expect(screen.queryByTestId("flaky-test_sso_login")).toBeNull();
    expect(screen.getByTestId("flaky-test_ws_reconnect")).toBeTruthy();
  });

  it("calls onToggleQuarantine with toggled state", () => {
    const onToggle = vi.fn();
    render(<FlakyTrackerFixture items={items} onToggleQuarantine={onToggle} />);

    fireEvent.click(screen.getByRole("button", { name: "Quarantine" }));
    expect(onToggle).toHaveBeenCalledWith("test_sso_login", true);

    fireEvent.click(screen.getByRole("button", { name: "Release" }));
    expect(onToggle).toHaveBeenCalledWith("test_ws_reconnect", false);
  });

  it("renders empty message when search matches nothing", () => {
    render(<FlakyTrackerFixture items={items} onToggleQuarantine={vi.fn()} />);

    fireEvent.change(screen.getByLabelText("Search flaky tests"), {
      target: { value: "nonexistent" },
    });
    expect(screen.getByText("No flaky tests match your filter.")).toBeTruthy();
  });
});
