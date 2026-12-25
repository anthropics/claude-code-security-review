#!/usr/bin/env python3
"""Regression tests for jq failure handling in action.yml."""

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


class TestJqInstallCheck:
    def test_install_step_requires_jq(self):
        action = load_action()
        install = step_by_name(action, "Install dependencies")
        script = install["run"]
        assert "command -v jq" in script
        assert "jq is required to parse scan results" in script

    def test_missing_jq_fails_install_step(self, tmp_path):
        action = load_action()
        install = step_by_name(action, "Install dependencies")
        script = substitute_expressions(
            install["run"],
            {
                "steps.claudecode-check.outputs.enable_claudecode": "false",
                "github.action_path": str(tmp_path / "action"),
            },
        )

        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        write_executable(bin_dir / "sudo", "#!/bin/bash\nexit 0\n")

        env = os.environ.copy()
        env["PATH"] = str(bin_dir)
        result = subprocess.run(
            ["/bin/bash", "-c", script],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
        )
        assert result.returncode != 0
        assert "jq is required to parse scan results" in result.stdout

    def test_present_jq_passes_install_step(self, tmp_path):
        action = load_action()
        install = step_by_name(action, "Install dependencies")
        script = substitute_expressions(
            install["run"],
            {
                "steps.claudecode-check.outputs.enable_claudecode": "false",
                "github.action_path": str(tmp_path / "action"),
            },
        )

        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        write_executable(bin_dir / "sudo", "#!/bin/bash\nexit 0\n")
        jq_path = subprocess.check_output(["bash", "-lc", "command -v jq"], text=True).strip()
        os.symlink(jq_path, bin_dir / "jq")

        env = os.environ.copy()
        env["PATH"] = f"{bin_dir}:/usr/bin:/bin"
        result = subprocess.run(
            ["/bin/bash", "-c", script],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stdout + result.stderr


class TestJqParseFailures:
    def _run_scan_step(self, tmp_path, results_json, hide_jq=False, jq_wrapper=None):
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
            textwrap.dedent(
                f"""\
                #!/bin/bash
                if [ "$1" = "-u" ]; then
                  cat <<'JSON'
                {results_json}
                JSON
                  exit 0
                fi
                exec python3 "$@"
                """
            ),
        )
        write_executable(bin_dir / "claude", "#!/bin/bash\necho 'claude 1.0.0'\n")

        path_parts = [str(bin_dir)]
        if hide_jq:
            for tool in ("wc", "head", "cat", "ls", "cp", "rm", "mkdir", "dirname"):
                tool_path = subprocess.check_output(
                    ["bash", "-lc", f"command -v {tool}"], text=True
                ).strip()
                os.symlink(tool_path, bin_dir / tool)
        elif jq_wrapper:
            write_executable(bin_dir / "jq", jq_wrapper)
            path_parts.extend(["/usr/bin", "/bin"])
        else:
            path_parts.append(os.environ.get("PATH", "/usr/bin:/bin"))

        github_output = tmp_path / "github_output"
        github_output.write_text("", encoding="utf-8")

        env = os.environ.copy()
        env["PATH"] = ":".join(path_parts)
        env["GITHUB_OUTPUT"] = str(github_output)
        env["GITHUB_TOKEN"] = "token"
        env["GITHUB_REPOSITORY"] = "owner/repo"
        env["PR_NUMBER"] = "7"
        env["ANTHROPIC_API_KEY"] = "test-key"
        env["CLAUDECODE_TIMEOUT"] = "1"
        env["ACTION_PATH"] = str(action_path)

        result = subprocess.run(
            ["/bin/bash", "-c", script],
            cwd=workspace,
            env=env,
            capture_output=True,
            text=True,
        )
        outputs = github_output.read_text(encoding="utf-8")
        return result, outputs, workspace

    def test_missing_jq_does_not_report_zero_findings_as_success(self, tmp_path):
        results = '{"findings": [{"severity": "HIGH", "file": "app.py", "line": 3}]}'
        result, outputs, workspace = self._run_scan_step(tmp_path, results, hide_jq=True)
        assert result.returncode != 0
        assert "jq is not available" in result.stdout
        assert "ClaudeCode found 0 security issues" not in result.stdout
        assert (workspace / "claudecode-results.json").exists()

    def test_invalid_json_fails_instead_of_falling_back_to_zero(self, tmp_path):
        result, outputs, workspace = self._run_scan_step(tmp_path, "not-json")
        assert result.returncode != 0
        assert "Could not parse" in result.stdout
        assert "findings_count=0" in outputs
        assert (workspace / "claudecode-results.json").read_text(encoding="utf-8").strip() == "not-json"

    def test_valid_findings_are_counted(self, tmp_path):
        results = '{"findings": [{"severity": "HIGH", "file": "app.py", "line": 3}, {"severity": "MEDIUM", "file": "b.py", "line": 8}]}'
        result, outputs, workspace = self._run_scan_step(tmp_path, results)
        assert result.returncode == 0, result.stdout + result.stderr
        assert "ClaudeCode found 2 security issues" in result.stdout
        assert "findings_count=2" in outputs
        findings = (workspace / "findings.json").read_text(encoding="utf-8")
        assert "app.py" in findings
        assert "b.py" in findings

    def test_null_findings_count_as_zero(self, tmp_path):
        result, outputs, workspace = self._run_scan_step(tmp_path, '{"findings": null}')
        assert result.returncode == 0, result.stdout + result.stderr
        assert "ClaudeCode found 0 security issues" in result.stdout
        assert "findings_count=0" in outputs
        assert (workspace / "findings.json").read_text(encoding="utf-8").strip() == "[]"

    def test_jq_extract_failure_does_not_write_empty_findings(self, tmp_path):
        jq_wrapper = textwrap.dedent(
            """\
            #!/bin/bash
            # Fail only the findings extraction redirect, succeed for earlier reads.
            for arg in "$@"; do
              if [ "$arg" = ".findings // []" ]; then
                exit 2
              fi
            done
            exec /usr/bin/jq "$@"
            """
        )
        results = '{"findings": [{"severity": "HIGH", "file": "app.py", "line": 3}]}'
        result, outputs, workspace = self._run_scan_step(
            tmp_path, results, jq_wrapper=jq_wrapper
        )
        assert result.returncode != 0
        assert "Could not extract findings array" in result.stdout
        assert not (workspace / "findings.json").exists()
