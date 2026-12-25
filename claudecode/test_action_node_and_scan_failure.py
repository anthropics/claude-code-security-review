#!/usr/bin/env python3
"""Regression tests for Node/CLI setup and failed-scan handling in action.yml."""

import os
import stat
import subprocess
import textwrap
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
ACTION_YML = REPO_ROOT / "action.yml"


def load_action():
    with ACTION_YML.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def step_by_name(action, name):
    for step in action["runs"]["steps"]:
        if step.get("name") == name:
            return step
    raise AssertionError(f"step not found: {name}")


def substitute_expressions(script, mapping):
    rendered = script
    for key, value in mapping.items():
        rendered = rendered.replace("${{ " + key + " }}", value)
        rendered = rendered.replace("${{" + key + "}}", value)
    return rendered


def write_executable(path, content):
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


class TestActionNodeAndCliRequirements:
    def test_action_uses_node_22(self):
        action = load_action()
        setup_node = step_by_name(action, "Set up Node.js")
        assert setup_node["with"]["node-version"] == "22"

    def test_install_step_requires_minimum_cli_version(self):
        action = load_action()
        install = step_by_name(action, "Install dependencies")
        script = install["run"]
        assert "2.1.280" in script
        assert "npm install -g @anthropic-ai/claude-code" in script
        assert "too old" in script

    def test_outdated_cli_fails_install_step(self, tmp_path):
        action = load_action()
        install = step_by_name(action, "Install dependencies")
        script = substitute_expressions(
            install["run"],
            {
                "steps.claudecode-check.outputs.enable_claudecode": "true",
                "github.action_path": str(tmp_path / "action"),
            },
        )

        action_path = tmp_path / "action"
        (action_path / "claudecode").mkdir(parents=True)
        (action_path / "claudecode" / "requirements.txt").write_text("", encoding="utf-8")

        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        write_executable(
            bin_dir / "pip",
            "#!/bin/bash\nexit 0\n",
        )
        write_executable(
            bin_dir / "npm",
            "#!/bin/bash\nexit 0\n",
        )
        write_executable(
            bin_dir / "claude",
            "#!/bin/bash\necho '2.1.197 (Claude Code)'\n",
        )
        write_executable(
            bin_dir / "sudo",
            "#!/bin/bash\nexit 0\n",
        )
        write_executable(
            bin_dir / "python",
            "#!/bin/bash\nexec python3 \"$@\"\n",
        )

        env = os.environ.copy()
        env["PATH"] = f"{bin_dir}:{env['PATH']}"
        result = subprocess.run(
            ["bash", "-c", script],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
        )
        assert result.returncode != 0
        assert "2.1.197" in result.stdout
        assert "2.1.280" in result.stdout

    def test_current_cli_passes_install_step(self, tmp_path):
        action = load_action()
        install = step_by_name(action, "Install dependencies")
        script = substitute_expressions(
            install["run"],
            {
                "steps.claudecode-check.outputs.enable_claudecode": "true",
                "github.action_path": str(tmp_path / "action"),
            },
        )

        action_path = tmp_path / "action"
        (action_path / "claudecode").mkdir(parents=True)
        (action_path / "claudecode" / "requirements.txt").write_text("", encoding="utf-8")

        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        write_executable(bin_dir / "pip", "#!/bin/bash\nexit 0\n")
        write_executable(bin_dir / "npm", "#!/bin/bash\nexit 0\n")
        write_executable(bin_dir / "claude", "#!/bin/bash\necho '2.1.358 (Claude Code)'\n")
        write_executable(bin_dir / "sudo", "#!/bin/bash\nexit 0\n")
        write_executable(bin_dir / "python", "#!/bin/bash\nexec python3 \"$@\"\n")

        env = os.environ.copy()
        env["PATH"] = f"{bin_dir}:{env['PATH']}"
        result = subprocess.run(
            ["bash", "-c", script],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert "Claude Code CLI version: 2.1.358" in result.stdout


class TestScanFailureHandling:
    def _run_scan_step(self, tmp_path, audit_script, extra_env=None):
        action = load_action()
        scan = step_by_name(action, "Run ClaudeCode scan")
        workspace = tmp_path / "workspace"
        action_path = tmp_path / "action"
        workspace.mkdir()
        (action_path / "claudecode").mkdir(parents=True)

        script = substitute_expressions(
            scan["run"],
            {
                "github.event_name": "pull_request",
                "github.action_path": str(action_path),
                "github.workspace": str(workspace),
            },
        )

        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        write_executable(
            bin_dir / "python",
            "#!/bin/bash\n" + audit_script,
        )
        write_executable(
            bin_dir / "claude",
            "#!/bin/bash\necho '2.1.358 (Claude Code)'\n",
        )

        github_output = tmp_path / "github_output"
        github_output.write_text("", encoding="utf-8")

        env = os.environ.copy()
        env["PATH"] = f"{bin_dir}:{env['PATH']}"
        env["GITHUB_OUTPUT"] = str(github_output)
        env["GITHUB_TOKEN"] = "token"
        env["GITHUB_REPOSITORY"] = "owner/repo"
        env["PR_NUMBER"] = "7"
        env["ANTHROPIC_API_KEY"] = "test-key"
        env["CLAUDECODE_TIMEOUT"] = "1"
        env["ACTION_PATH"] = str(action_path)
        if extra_env:
            env.update(extra_env)

        result = subprocess.run(
            ["bash", "-c", script],
            cwd=workspace,
            env=env,
            capture_output=True,
            text=True,
        )
        outputs = github_output.read_text(encoding="utf-8")
        return result, outputs, workspace, action_path

    def test_error_result_fails_the_step_and_keeps_artifacts(self, tmp_path):
        audit_script = textwrap.dedent(
            """\
            if [ "$1" = "-u" ]; then
              echo '{"error": "Security audit failed: Claude Code 2.1.197 does not support this model"}'
              echo "API Error: 400" >&2
              exit 1
            fi
            exec python3 "$@"
            """
        )
        result, outputs, workspace, action_path = self._run_scan_step(tmp_path, audit_script)
        assert result.returncode != 0
        assert "Security scan did not complete" in result.stdout
        assert "does not support this model" in result.stdout
        assert (workspace / "claudecode-results.json").exists()
        assert (workspace / "claudecode-error.log").exists()
        assert "findings_count=0" in outputs

    def test_missing_results_file_fails_the_step(self, tmp_path):
        audit_script = textwrap.dedent(
            """\
            if [ "$1" = "-u" ]; then
              rm -f claudecode/claudecode-results.json
              echo "audit crashed" >&2
              exit 1
            fi
            exec python3 "$@"
            """
        )
        result, outputs, workspace, _ = self._run_scan_step(tmp_path, audit_script)
        assert result.returncode != 0
        assert "results file not found" in result.stdout
        assert (workspace / "claudecode-error.log").exists()

    def test_empty_results_file_fails_the_step(self, tmp_path):
        audit_script = textwrap.dedent(
            """\
            if [ "$1" = "-u" ]; then
              : > claudecode/claudecode-results.json
              exit 1
            fi
            exec python3 "$@"
            """
        )
        result, _, workspace, _ = self._run_scan_step(tmp_path, audit_script)
        assert result.returncode != 0
        assert "empty or invalid" in result.stdout
        assert (workspace / "claudecode-results.json").exists()

    def test_high_severity_findings_still_succeed(self, tmp_path):
        audit_script = textwrap.dedent(
            """\
            if [ "$1" = "-u" ]; then
              echo '{"findings": [{"severity": "HIGH", "file": "app.py", "line": 1}]}'
              exit 1
            fi
            exec python3 "$@"
            """
        )
        result, outputs, workspace, action_path = self._run_scan_step(tmp_path, audit_script)
        assert result.returncode == 0, result.stdout + result.stderr
        assert "ClaudeCode found 1 security issues" in result.stdout
        assert "findings_count=1" in outputs
        assert (workspace / "findings.json").exists()
        assert (action_path / "findings.json").exists()

    def test_clean_scan_succeeds(self, tmp_path):
        audit_script = textwrap.dedent(
            """\
            if [ "$1" = "-u" ]; then
              echo '{"findings": []}'
              exit 0
            fi
            exec python3 "$@"
            """
        )
        result, outputs, workspace, _ = self._run_scan_step(tmp_path, audit_script)
        assert result.returncode == 0, result.stdout + result.stderr
        assert "ClaudeCode found 0 security issues" in result.stdout
        assert "findings_count=0" in outputs
        assert (workspace / "claudecode-results.json").exists()
