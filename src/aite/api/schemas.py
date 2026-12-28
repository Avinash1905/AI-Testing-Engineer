"""Request and response schemas for the `aite` HTTP API.

Uses Pydantic v2 models when available and falls back cleanly to typed
dataclasses when `pydantic` is not installed.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Type, TypeVar

T = TypeVar("T")

try:
    from pydantic import BaseModel, Field

    PYDANTIC_AVAILABLE = True
except ImportError:  # pragma: no cover
    BaseModel = object  # type: ignore[misc,assignment]
    Field = None  # type: ignore[assignment]
    PYDANTIC_AVAILABLE = False


def dump_model(model: Any) -> Dict[str, Any]:
    """Serialize either a Pydantic model or dataclass fallback to a dict."""
    if hasattr(model, "model_dump"):
        return dict(model.model_dump())
    if hasattr(model, "dict") and callable(model.dict):
        return dict(model.dict())
    if hasattr(model, "__dataclass_fields__"):
        return asdict(model)
    if isinstance(model, dict):
        return dict(model)
    raise TypeError(f"Unsupported schema object: {type(model)!r}")


def load_model(cls: Type[T], payload: Dict[str, Any]) -> T:
    """Deserialize a dict into either a Pydantic model or dataclass fallback."""
    if hasattr(cls, "model_validate"):
        return cls.model_validate(payload)  # type: ignore[attr-defined,no-any-return]
    return cls(**payload)  # type: ignore[arg-type]


if PYDANTIC_AVAILABLE:

    class ScanRequest(BaseModel):
        repo_path: str = Field(..., min_length=1, description="Absolute or relative repo path")
        include_globs: List[str] = Field(default_factory=lambda: ["src/**/*.py", "frontend/src/**/*.ts*"])
        exclude_globs: List[str] = Field(default_factory=lambda: ["**/node_modules/**", "**/.venv/**"])

    class DiscoveredUnit(BaseModel):
        name: str
        kind: str = "function"
        file_path: str
        line: int = 1
        complexity: int = 1
        covered: bool = False

    class ScanResponse(BaseModel):
        scan_id: str
        repo_path: str
        files_scanned: int
        units: List[DiscoveredUnit] = Field(default_factory=list)
        coverage_estimate: float = 0.0

    class GenerateRequest(BaseModel):
        scan_id: Optional[str] = None
        repo_path: str = Field(..., min_length=1)
        targets: List[str] = Field(default_factory=list)
        framework: str = "pytest"
        include_edge_cases: bool = True
        include_property_tests: bool = False
        max_tests_per_target: int = Field(default=5, ge=1, le=50)

    class GeneratedTestCase(BaseModel):
        test_id: str
        target: str
        file_path: str
        framework: str = "pytest"
        code: str
        tags: List[str] = Field(default_factory=list)

    class GenerateResponse(BaseModel):
        generation_id: str
        framework: str
        tests: List[GeneratedTestCase] = Field(default_factory=list)
        estimated_mutation_score: float = 0.0

    class RunRequest(BaseModel):
        repo_path: str = Field(..., min_length=1)
        command: str = "pytest"
        shards: int = Field(default=1, ge=1, le=32)
        retries: int = Field(default=1, ge=0, le=5)
        targets: List[str] = Field(default_factory=list)

    class TestFailure(BaseModel):
        test_name: str
        error_type: str
        message: str
        cluster_id: str = "default"
        suggested_fix: Optional[str] = None

    class RunResponse(BaseModel):
        run_id: str
        status: str = "completed"
        total: int = 0
        passed: int = 0
        failed: int = 0
        flaky: int = 0
        duration_ms: float = 0.0
        coverage_pct: float = 0.0
        failures: List[TestFailure] = Field(default_factory=list)

    class CoverageModule(BaseModel):
        module: str
        line_coverage: float
        branch_coverage: float
        uncovered_lines: List[int] = Field(default_factory=list)

    class CoverageReport(BaseModel):
        run_id: str
        overall_line_pct: float
        overall_branch_pct: float
        modules: List[CoverageModule] = Field(default_factory=list)

    class FlakyTestEntry(BaseModel):
        test_name: str
        flake_rate: float
        runs_observed: int
        last_seen: str
        quarantined: bool = False

    class RepairRequest(BaseModel):
        run_id: str
        test_name: str
        error_message: str
        source_snippet: str = ""

    class RepairSuggestion(BaseModel):
        repair_id: str
        run_id: str
        test_name: str
        confidence: float
        patch_diff: str
        rationale: str

else:

    @dataclass
    class ScanRequest:  # type: ignore[no-redef]
        repo_path: str
        include_globs: List[str] = field(default_factory=lambda: ["src/**/*.py", "frontend/src/**/*.ts*"])
        exclude_globs: List[str] = field(default_factory=lambda: ["**/node_modules/**", "**/.venv/**"])

        def __post_init__(self) -> None:
            if not self.repo_path:
                raise ValueError("repo_path must not be empty")

    @dataclass
    class DiscoveredUnit:  # type: ignore[no-redef]
        name: str
        kind: str = "function"
        file_path: str = ""
        line: int = 1
        complexity: int = 1
        covered: bool = False

    @dataclass
    class ScanResponse:  # type: ignore[no-redef]
        scan_id: str
        repo_path: str
        files_scanned: int
        units: List[DiscoveredUnit] = field(default_factory=list)
        coverage_estimate: float = 0.0

    @dataclass
    class GenerateRequest:  # type: ignore[no-redef]
        repo_path: str
        scan_id: Optional[str] = None
        targets: List[str] = field(default_factory=list)
        framework: str = "pytest"
        include_edge_cases: bool = True
        include_property_tests: bool = False
        max_tests_per_target: int = 5

        def __post_init__(self) -> None:
            if not self.repo_path:
                raise ValueError("repo_path must not be empty")
            if not (1 <= self.max_tests_per_target <= 50):
                raise ValueError("max_tests_per_target must be between 1 and 50")

    @dataclass
    class GeneratedTestCase:  # type: ignore[no-redef]
        test_id: str
        target: str
        file_path: str
        code: str
        framework: str = "pytest"
        tags: List[str] = field(default_factory=list)

    @dataclass
    class GenerateResponse:  # type: ignore[no-redef]
        generation_id: str
        framework: str
        tests: List[GeneratedTestCase] = field(default_factory=list)
        estimated_mutation_score: float = 0.0

    @dataclass
    class RunRequest:  # type: ignore[no-redef]
        repo_path: str
        command: str = "pytest"
        shards: int = 1
        retries: int = 1
        targets: List[str] = field(default_factory=list)

        def __post_init__(self) -> None:
            if not self.repo_path:
                raise ValueError("repo_path must not be empty")
            if not (1 <= self.shards <= 32):
                raise ValueError("shards must be between 1 and 32")

    @dataclass
    class TestFailure:  # type: ignore[no-redef]
        test_name: str
        error_type: str
        message: str
        cluster_id: str = "default"
        suggested_fix: Optional[str] = None

    @dataclass
    class RunResponse:  # type: ignore[no-redef]
        run_id: str
        status: str = "completed"
        total: int = 0
        passed: int = 0
        failed: int = 0
        flaky: int = 0
        duration_ms: float = 0.0
        coverage_pct: float = 0.0
        failures: List[TestFailure] = field(default_factory=list)

    @dataclass
    class CoverageModule:  # type: ignore[no-redef]
        module: str
        line_coverage: float
        branch_coverage: float
        uncovered_lines: List[int] = field(default_factory=list)

    @dataclass
    class CoverageReport:  # type: ignore[no-redef]
        run_id: str
        overall_line_pct: float
        overall_branch_pct: float
        modules: List[CoverageModule] = field(default_factory=list)

    @dataclass
    class FlakyTestEntry:  # type: ignore[no-redef]
        test_name: str
        flake_rate: float
        runs_observed: int
        last_seen: str
        quarantined: bool = False

    @dataclass
    class RepairRequest:  # type: ignore[no-redef]
        run_id: str
        test_name: str
        error_message: str
        source_snippet: str = ""

    @dataclass
    class RepairSuggestion:  # type: ignore[no-redef]
        repair_id: str
        run_id: str
        test_name: str
        confidence: float
        patch_diff: str
        rationale: str


__all__ = [
    "CoverageModule",
    "CoverageReport",
    "DiscoveredUnit",
    "FlakyTestEntry",
    "GenerateRequest",
    "GenerateResponse",
    "GeneratedTestCase",
    "PYDANTIC_AVAILABLE",
    "RepairRequest",
    "RepairSuggestion",
    "RunRequest",
    "RunResponse",
    "ScanRequest",
    "ScanResponse",
    "TestFailure",
    "dump_model",
    "load_model",
]
