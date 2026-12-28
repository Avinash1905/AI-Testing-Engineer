"""GitHub Actions YAML workflow generator for automated test pipelines."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class WorkflowStep:
    """Single step in a GitHub Actions job."""

    name: str
    uses: str | None = None
    run: str | None = None
    with_args: dict[str, str] = field(default_factory=dict)
    env: dict[str, str] = field(default_factory=dict)
    if_expr: str | None = None


@dataclass(frozen=True, slots=True)
class WorkflowConfig:
    """Declarative settings controlling generated CI workflow YAML."""

    name: str = "CI Tests"
    python_versions: tuple[str, ...] = ("3.10", "3.11", "3.12")
    branches: tuple[str, ...] = ("main",)
    os_matrix: tuple[str, ...] = ("ubuntu-latest",)
    test_command: str = "pytest --junitxml=reports/junit.xml --cov=src --cov-report=xml:reports/coverage.xml"
    install_command: str = "python -m pip install -e .[dev]"
    upload_artifacts: bool = True
    junit_path: str = "reports/junit.xml"
    coverage_path: str = "reports/coverage.xml"
    timeout_minutes: int = 20
    concurrency_cancel: bool = True
    extra_steps: tuple[WorkflowStep, ...] = ()
    env: dict[str, str] = field(default_factory=dict)
    schedule_cron: str | None = None


class GitHubActionsGenerator:
    """Renders deterministic GitHub Actions workflow YAML without PyYAML."""

    def generate(self, config: WorkflowConfig | None = None) -> str:
        """Render a complete workflow YAML document from `config`."""
        cfg = config or WorkflowConfig()
        if not cfg.python_versions:
            raise ValueError("python_versions must contain at least one version.")
        if not cfg.os_matrix:
            raise ValueError("os_matrix must contain at least one runner OS.")

        lines: list[str] = [f"name: {_yaml_scalar(cfg.name)}", "", "on:"]
        branch_list = ", ".join(_yaml_scalar(b) for b in cfg.branches)
        lines.extend(
            [
                "  push:",
                f"    branches: [{branch_list}]",
                "  pull_request:",
                f"    branches: [{branch_list}]",
            ]
        )
        if cfg.schedule_cron:
            lines.extend(
                [
                    "  schedule:",
                    f"    - cron: {_yaml_scalar(cfg.schedule_cron)}",
                ]
            )
        lines.append("  workflow_dispatch:")

        if cfg.concurrency_cancel:
            lines.extend(
                [
                    "",
                    "concurrency:",
                    "  group: ${{ github.workflow }}-${{ github.ref }}",
                    "  cancel-in-progress: true",
                ]
            )

        lines.extend(["", "permissions:", "  contents: read", "  checks: write"])

        if cfg.env:
            lines.extend(["", "env:"])
            for key, value in sorted(cfg.env.items()):
                lines.append(f"  {key}: {_yaml_scalar(value)}")

        os_list = ", ".join(_yaml_scalar(os_name) for os_name in cfg.os_matrix)
        py_list = ", ".join(_yaml_scalar(ver) for ver in cfg.python_versions)
        lines.extend(
            [
                "",
                "jobs:",
                "  test:",
                f"    name: Test (${{{{ matrix.os }}}}, Python ${{{{ matrix.python-version }}}})",
                "    runs-on: ${{ matrix.os }}",
                f"    timeout-minutes: {max(1, cfg.timeout_minutes)}",
                "    strategy:",
                "      fail-fast: false",
                "      matrix:",
                f"        os: [{os_list}]",
                f"        python-version: [{py_list}]",
                "    steps:",
            ]
        )

        steps = self._default_steps(cfg)
        steps.extend(cfg.extra_steps)
        for step in steps:
            lines.extend(self._render_step(step))

        return "\n".join(lines) + "\n"

    @staticmethod
    def _default_steps(cfg: WorkflowConfig) -> list[WorkflowStep]:
        steps: list[WorkflowStep] = [
            WorkflowStep(name="Checkout repository", uses="actions/checkout@v4"),
            WorkflowStep(
                name="Set up Python",
                uses="actions/setup-python@v5",
                with_args={
                    "python-version": "${{ matrix.python-version }}",
                    "cache": "pip",
                },
            ),
            WorkflowStep(
                name="Install dependencies",
                run=f"python -m pip install --upgrade pip\n{cfg.install_command}",
            ),
            WorkflowStep(
                name="Run test suite",
                run=f"mkdir -p reports\n{cfg.test_command}",
            ),
        ]
        if cfg.upload_artifacts:
            steps.append(
                WorkflowStep(
                    name="Upload test and coverage reports",
                    uses="actions/upload-artifact@v4",
                    if_expr="always()",
                    with_args={
                        "name": "test-reports-${{ matrix.os }}-py${{ matrix.python-version }}",
                        "path": f"{cfg.junit_path}\n{cfg.coverage_path}",
                        "if-no-files-found": "warn",
                    },
                )
            )
        return steps

    @staticmethod
    def _render_step(step: WorkflowStep) -> list[str]:
        out = [f"      - name: {_yaml_scalar(step.name)}"]
        if step.if_expr:
            out.append(f"        if: {step.if_expr}")
        if step.uses:
            out.append(f"        uses: {step.uses}")
        if step.with_args:
            out.append("        with:")
            for key, value in step.with_args.items():
                if "\n" in value:
                    out.append(f"          {key}: |")
                    for line in value.splitlines():
                        out.append(f"            {line}")
                else:
                    out.append(f"          {key}: {_yaml_scalar(value)}")
        if step.env:
            out.append("        env:")
            for key, value in sorted(step.env.items()):
                out.append(f"          {key}: {_yaml_scalar(value)}")
        if step.run:
            if "\n" in step.run:
                out.append("        run: |")
                for line in step.run.splitlines():
                    out.append(f"          {line}")
            else:
                out.append(f"        run: {_yaml_scalar(step.run)}")
        return out


def generate_workflow_yaml(config: WorkflowConfig | None = None) -> str:
    """Convenience helper wrapping GitHubActionsGenerator.generate()."""
    return GitHubActionsGenerator().generate(config)


def _yaml_scalar(value: str) -> str:
    if value == "":
        return '""'
    needs_quotes = (
        any(ch in value for ch in (":", "#", "[", "]", "{", "}", ",", "*", "&", "!"))
        or value.startswith((" ", "-", "?", "'", '"'))
        or value.endswith(" ")
        or value.lower() in {"true", "false", "null", "yes", "no"}
        or value.replace(".", "", 1).isdigit()
    )
    if needs_quotes:
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return value
