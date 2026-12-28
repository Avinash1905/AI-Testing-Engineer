import React from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

interface DashboardMetrics {
  totalSuites: number;
  passRate: number;
  flakyCount: number;
  coveragePct: number;
}

interface DashboardProps {
  metrics: DashboardMetrics;
  loading?: boolean;
  error?: string | null;
  onRefresh: () => void;
}

function DashboardFixture({ metrics, loading = false, error = null, onRefresh }: DashboardProps) {
  if (loading) {
    return <div role="status">Loading dashboard metrics...</div>;
  }
  if (error) {
    return (
      <div role="alert">
        <p>{error}</p>
        <button type="button" onClick={onRefresh}>
          Retry
        </button>
      </div>
    );
  }
  return (
    <section aria-label="AI Testing Engineer Dashboard">
      <h1>Test Intelligence Overview</h1>
      <dl>
        <div>
          <dt>Total Suites</dt>
          <dd data-testid="total-suites">{metrics.totalSuites}</dd>
        </div>
        <div>
          <dt>Pass Rate</dt>
          <dd data-testid="pass-rate">{metrics.passRate.toFixed(1)}%</dd>
        </div>
        <div>
          <dt>Flaky Tests</dt>
          <dd data-testid="flaky-count">{metrics.flakyCount}</dd>
        </div>
        <div>
          <dt>Coverage</dt>
          <dd data-testid="coverage-pct">{metrics.coveragePct.toFixed(1)}%</dd>
        </div>
      </dl>
      <button type="button" onClick={onRefresh}>
        Refresh Metrics
      </button>
    </section>
  );
}

describe("Dashboard", () => {
  const sampleMetrics: DashboardMetrics = {
    totalSuites: 18,
    passRate: 94.25,
    flakyCount: 2,
    coveragePct: 86.4,
  };

  it("renders formatted summary KPIs", () => {
    render(<DashboardFixture metrics={sampleMetrics} onRefresh={vi.fn()} />);

    expect(screen.getByRole("heading", { name: "Test Intelligence Overview" })).toBeTruthy();
    expect(screen.getByTestId("total-suites").textContent).toBe("18");
    expect(screen.getByTestId("pass-rate").textContent).toBe("94.3%");
    expect(screen.getByTestId("flaky-count").textContent).toBe("2");
    expect(screen.getByTestId("coverage-pct").textContent).toBe("86.4%");
  });

  it("invokes onRefresh when the refresh button is clicked", () => {
    const onRefresh = vi.fn();
    render(<DashboardFixture metrics={sampleMetrics} onRefresh={onRefresh} />);

    fireEvent.click(screen.getByRole("button", { name: "Refresh Metrics" }));
    expect(onRefresh).toHaveBeenCalledTimes(1);
  });

  it("displays loading state before metrics arrive", () => {
    render(<DashboardFixture metrics={sampleMetrics} loading onRefresh={vi.fn()} />);

    expect(screen.getByRole("status").textContent).toContain("Loading dashboard metrics");
  });

  it("renders error alert with retry action", () => {
    const onRefresh = vi.fn();
    render(
      <DashboardFixture
        metrics={sampleMetrics}
        error="Failed to reach API"
        onRefresh={onRefresh}
      />,
    );

    expect(screen.getByRole("alert").textContent).toContain("Failed to reach API");
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(onRefresh).toHaveBeenCalledTimes(1);
  });
});
