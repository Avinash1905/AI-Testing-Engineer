import type {
  CoverageReport,
  FlakyTestEntry,
  GenerateResponse,
  RepairSuggestion,
  RunSummary,
  ScanResponse,
} from "./types";

const BASE_URL = (import.meta.env?.VITE_API_BASE_URL as string | undefined) ?? "http://127.0.0.1:8000";

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${BASE_URL}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });
  if (!response.ok) {
    throw new Error(`API request failed (${response.status}): ${path}`);
  }
  return (await response.json()) as T;
}

export const aiteApi = {
  scan(repoPath: string): Promise<ScanResponse> {
    return requestJson<ScanResponse>("/api/v1/scan", {
      method: "POST",
      body: JSON.stringify({ repo_path: repoPath }),
    });
  },
  generate(payload: {
    repo_path: string;
    targets: string[];
    framework: "pytest" | "vitest";
    include_edge_cases: boolean;
  }): Promise<GenerateResponse> {
    return requestJson<GenerateResponse>("/api/v1/generate", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  listRuns(limit = 20): Promise<RunSummary[]> {
    return requestJson<RunSummary[]>(`/api/v1/runs?limit=${limit}`);
  },
  getCoverage(runId: string): Promise<CoverageReport> {
    return requestJson<CoverageReport>(`/api/v1/coverage/${encodeURIComponent(runId)}`);
  },
  listFlaky(): Promise<FlakyTestEntry[]> {
    return requestJson<FlakyTestEntry[]>("/api/v1/flaky");
  },
  suggestRepair(payload: {
    run_id: string;
    test_name: string;
    error_message: string;
  }): Promise<RepairSuggestion> {
    return requestJson<RepairSuggestion>("/api/v1/repair", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
};
