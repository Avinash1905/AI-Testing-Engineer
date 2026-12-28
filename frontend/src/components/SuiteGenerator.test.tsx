import React, { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

interface SuiteRequest {
  targetPath: string;
  framework: "pytest" | "vitest";
  includeEdgeCases: boolean;
}

interface SuiteGeneratorProps {
  onGenerate: (request: SuiteRequest) => void;
  submitting?: boolean;
}

function SuiteGeneratorFixture({ onGenerate, submitting = false }: SuiteGeneratorProps) {
  const [targetPath, setTargetPath] = useState("");
  const [framework, setFramework] = useState<"pytest" | "vitest">("pytest");
  const [includeEdgeCases, setIncludeEdgeCases] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    const cleaned = targetPath.trim();
    if (!cleaned) {
      setError("Target file path is required.");
      return;
    }
    setError(null);
    onGenerate({ targetPath: cleaned, framework, includeEdgeCases });
  };

  return (
    <form onSubmit={handleSubmit} aria-label="Generate Test Suite">
      <label htmlFor="target-path">Target Path</label>
      <input
        id="target-path"
        value={targetPath}
        onChange={(e) => setTargetPath(e.target.value)}
        placeholder="src/billing.py"
      />
      <label htmlFor="framework-select">Framework</label>
      <select
        id="framework-select"
        value={framework}
        onChange={(e) => setFramework(e.target.value as "pytest" | "vitest")}
      >
        <option value="pytest">pytest</option>
        <option value="vitest">vitest</option>
      </select>
      <label>
        <input
          type="checkbox"
          checked={includeEdgeCases}
          onChange={(e) => setIncludeEdgeCases(e.target.checked)}
        />
        Include edge cases
      </label>
      {error && <p role="alert">{error}</p>}
      <button type="submit" disabled={submitting}>
        {submitting ? "Generating..." : "Generate Suite"}
      </button>
    </form>
  );
}

describe("SuiteGenerator", () => {
  it("validates required target path before submitting", () => {
    const onGenerate = vi.fn();
    render(<SuiteGeneratorFixture onGenerate={onGenerate} />);

    fireEvent.click(screen.getByRole("button", { name: "Generate Suite" }));
    expect(screen.getByRole("alert").textContent).toBe("Target file path is required.");
    expect(onGenerate).not.toHaveBeenCalled();
  });

  it("submits trimmed path, selected framework, and edge-case option", () => {
    const onGenerate = vi.fn();
    render(<SuiteGeneratorFixture onGenerate={onGenerate} />);

    fireEvent.change(screen.getByLabelText("Target Path"), {
      target: { value: "  frontend/src/App.tsx  " },
    });
    fireEvent.change(screen.getByLabelText("Framework"), {
      target: { value: "vitest" },
    });
    fireEvent.click(screen.getByLabelText("Include edge cases"));
    fireEvent.click(screen.getByRole("button", { name: "Generate Suite" }));

    expect(onGenerate).toHaveBeenCalledWith({
      targetPath: "frontend/src/App.tsx",
      framework: "vitest",
      includeEdgeCases: false,
    });
  });

  it("disables submit button while generating", () => {
    render(<SuiteGeneratorFixture onGenerate={vi.fn()} submitting />);

    const button = screen.getByRole("button", { name: "Generating..." }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
  });
});
