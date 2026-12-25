#!/usr/bin/env python3
"""Regression tests for the /security-review configurable base ref."""

import os
import re
import subprocess
from pathlib import Path

COMMAND_FILE = Path(__file__).resolve().parents[1] / ".claude" / "commands" / "security-review.md"
BANG_COMMAND = re.compile(r"!`([^`]+)`")


def command_text():
    return COMMAND_FILE.read_text(encoding="utf-8")


def bang_commands():
    return BANG_COMMAND.findall(command_text())


def render_command(command, arguments):
    return command.replace("$ARGUMENTS", arguments)


def run_git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)


def init_repo(tmp_path, with_origin_head=True):
    repo = tmp_path / "repo"
    repo.mkdir()
    run_git(repo, "init", "-b", "main")
    run_git(repo, "config", "user.email", "dev@example.com")
    run_git(repo, "config", "user.name", "Dev")
    (repo / "app.py").write_text("print('base')\n", encoding="utf-8")
    run_git(repo, "add", "app.py")
    run_git(repo, "commit", "-m", "base")

    if with_origin_head:
        remote = tmp_path / "origin.git"
        run_git(tmp_path, "init", "--bare", str(remote))
        run_git(repo, "remote", "add", "origin", str(remote))
        run_git(repo, "push", "-u", "origin", "main")
        run_git(repo, "remote", "set-head", "origin", "main")

    run_git(repo, "checkout", "-b", "feature")
    (repo / "app.py").write_text("print('changed')\n", encoding="utf-8")
    run_git(repo, "add", "app.py")
    run_git(repo, "commit", "-m", "change app")
    return repo


def run_bang(repo, command, arguments=""):
    rendered = render_command(command, arguments)
    return subprocess.run(
        ["/bin/bash", "-c", rendered],
        cwd=repo,
        capture_output=True,
        text=True,
        env=os.environ.copy(),
    )


class TestSecurityReviewBaseRef:
    def test_command_keeps_origin_head_default_and_accepts_arguments(self):
        text = command_text()
        assert "argument-hint: [base-ref]" in text
        assert "$ARGUMENTS" in text
        assert "origin/HEAD" in text
        assert "git diff --name-only origin/HEAD..." not in text
        commands = bang_commands()
        assert any("git rev-parse --verify" in command for command in commands)
        assert any('git diff --name-only "${BASE_REF}..."' in command for command in commands)
        assert any('git log --no-decorate "${BASE_REF}..."' in command for command in commands)
        assert any('git diff --merge-base "$BASE_REF"' in command for command in commands)

    def test_default_base_ref_uses_origin_head(self, tmp_path):
        repo = init_repo(tmp_path, with_origin_head=True)
        commands = bang_commands()
        files_cmd = next(command for command in commands if "git diff --name-only" in command)
        diff_cmd = next(command for command in commands if "git diff --merge-base" in command)

        files = run_bang(repo, files_cmd)
        diff = run_bang(repo, diff_cmd)
        assert files.returncode == 0, files.stdout + files.stderr
        assert diff.returncode == 0, diff.stdout + diff.stderr
        assert "app.py" in files.stdout
        assert "print('changed')" in diff.stdout

    def test_explicit_base_ref_works_without_origin_head(self, tmp_path):
        repo = init_repo(tmp_path, with_origin_head=False)
        remotes_before = subprocess.check_output(["git", "remote"], cwd=repo, text=True)
        commands = bang_commands()
        base_cmd = next(command for command in commands if "git rev-parse --verify" in command and "git diff" not in command and "git log" not in command)
        files_cmd = next(command for command in commands if "git diff --name-only" in command)
        log_cmd = next(command for command in commands if "git log --no-decorate" in command)
        diff_cmd = next(command for command in commands if "git diff --merge-base" in command)

        default_files = run_bang(repo, files_cmd)
        assert default_files.returncode != 0

        base = run_bang(repo, base_cmd, "main")
        files = run_bang(repo, files_cmd, "main")
        log = run_bang(repo, log_cmd, "main")
        diff = run_bang(repo, diff_cmd, "main")
        remotes_after = subprocess.check_output(["git", "remote"], cwd=repo, text=True)

        assert base.returncode == 0, base.stdout + base.stderr
        assert base.stdout.strip() == "main"
        assert files.returncode == 0, files.stdout + files.stderr
        assert "app.py" in files.stdout
        assert log.returncode == 0, log.stdout + log.stderr
        assert "change app" in log.stdout
        assert diff.returncode == 0, diff.stdout + diff.stderr
        assert "print('changed')" in diff.stdout
        assert remotes_after == remotes_before

    def test_invalid_or_missing_base_ref_fails(self, tmp_path):
        repo = init_repo(tmp_path, with_origin_head=False)
        files_cmd = next(command for command in bang_commands() if "git diff --name-only" in command)

        missing = run_bang(repo, files_cmd, "does-not-exist")
        injected = run_bang(repo, files_cmd, "main; echo pwned")
        dashed = run_bang(repo, files_cmd, "-evil")

        assert missing.returncode != 0
        assert "does not resolve to a commit" in missing.stdout
        assert injected.returncode != 0
        assert injected.stdout.strip() == "Invalid base ref: main; echo pwned"
        assert dashed.returncode != 0
        assert "Invalid base ref" in dashed.stdout
