#!/usr/bin/env python3
"""Regression tests for marker-cache commit checks in action.yml."""

import json
import os
import stat
import subprocess
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
ACTION_YML = REPO_ROOT / "action.yml"
CURRENT_SHA = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
PREVIOUS_SHA = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"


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


class TestMarkerCacheCommitCheck:
    def test_restore_keys_are_not_used(self):
        action = load_action()
        restore = step_by_name(action, "Check ClaudeCode run history")
        assert "restore-keys" not in restore.get("with", {})
        assert "${{ github.sha }}" in restore["with"]["key"]

    def test_enablement_compares_marker_sha(self):
        action = load_action()
        check = step_by_name(action, "Determine ClaudeCode enablement")
        assert check["env"]["SHA"] == "${{ github.sha }}"
        assert "marker.json" in check["run"]
        assert "MARKER_SHA" in check["run"]

    def _run_enablement(self, tmp_path, marker=None, run_every_commit="false"):
        action = load_action()
        check = step_by_name(action, "Determine ClaudeCode enablement")
        script = substitute_expressions(
            check["run"],
            {
                "github.event_name": "pull_request",
                "steps.claudecode-history.outputs.cache-hit": "true",
            },
        )

        if marker is not None:
            marker_dir = tmp_path / ".claudecode-marker"
            marker_dir.mkdir()
            if isinstance(marker, str):
                (marker_dir / "marker.json").write_text(marker, encoding="utf-8")
            else:
                (marker_dir / "marker.json").write_text(json.dumps(marker), encoding="utf-8")

        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        write_executable(bin_dir / "python", "#!/bin/bash\nexec python3 \"$@\"\n")

        github_output = tmp_path / "github_output"
        github_output.write_text("", encoding="utf-8")

        env = os.environ.copy()
        env["PATH"] = f"{bin_dir}:{env['PATH']}"
        env["GITHUB_OUTPUT"] = str(github_output)
        env["PR_NUMBER"] = "42"
        env["RUN_EVERY_COMMIT"] = run_every_commit
        env["SHA"] = CURRENT_SHA

        result = subprocess.run(
            ["/bin/bash", "-c", script],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
        )
        outputs = github_output.read_text(encoding="utf-8")
        return result, outputs

    def test_matching_marker_skips_scan(self, tmp_path):
        result, outputs = self._run_enablement(
            tmp_path,
            marker={"sha": CURRENT_SHA, "status": "reserved"},
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert "enable_claudecode=false" in outputs
        assert (tmp_path / ".claudecode-marker" / "marker.json").exists()

    def test_marker_from_earlier_commit_does_not_skip_scan(self, tmp_path):
        result, outputs = self._run_enablement(
            tmp_path,
            marker={"sha": PREVIOUS_SHA, "status": "reserved"},
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert "enable_claudecode=true" in outputs
        assert "Ignoring marker restored from commit" in result.stdout
        assert PREVIOUS_SHA in result.stdout
        assert not (tmp_path / ".claudecode-marker").exists()

    def test_unreadable_marker_does_not_skip_scan(self, tmp_path):
        result, outputs = self._run_enablement(tmp_path, marker="{not-json")
        assert result.returncode == 0, result.stdout + result.stderr
        assert "enable_claudecode=true" in outputs
        assert not (tmp_path / ".claudecode-marker").exists()

    def test_missing_marker_runs_scan(self, tmp_path):
        result, outputs = self._run_enablement(tmp_path)
        assert result.returncode == 0, result.stdout + result.stderr
        assert "enable_claudecode=true" in outputs
        assert f"ClaudeCode will run for PR #42 (commit {CURRENT_SHA})" in result.stdout

    def test_run_every_commit_still_runs_with_matching_marker(self, tmp_path):
        result, outputs = self._run_enablement(
            tmp_path,
            marker={"sha": CURRENT_SHA, "status": "reserved"},
            run_every_commit="true",
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert "enable_claudecode=true" in outputs
        assert "run-every-commit is enabled" in result.stdout
