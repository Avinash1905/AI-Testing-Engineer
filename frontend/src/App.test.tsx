import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import App from "./App";

describe("App console", () => {
  it("renders dashboard heading and KPIs by default", () => {
    render(<App />);
    expect(screen.getByText("AI-Testing-Engineer Console")).toBeTruthy();
    expect(screen.getByText("Suite Health Overview")).toBeTruthy();
    expect(screen.getByText("86.4%")).toBeTruthy();
  });

  it("switches across coverage, flaky, generator, and repair tabs", () => {
    render(<App />);

    fireEvent.click(screen.getByRole("button", { name: "Coverage" }));
    expect(screen.getByText(/Coverage Report — run-demo-001/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Flaky" }));
    expect(screen.getByText("Flaky Test Tracker")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Quarantine" }));
    expect(screen.getByText("Quarantined")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Generator" }));
    expect(screen.getByText("Generate Test Suite")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Repair" }));
    expect(screen.getByText("Automated Repair Console")).toBeTruthy();
  });
});
