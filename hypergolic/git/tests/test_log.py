"""Tests for git/log.py."""

import subprocess
from pathlib import Path
from unittest.mock import patch

from hypergolic.git.log import get_git_commit_detail, get_git_log


def _ok(stdout=""):
    return subprocess.CompletedProcess([], 0, stdout=stdout, stderr="")


# ── get_git_log ─────────────────────────────────────────────────────


def test_get_git_log_default_repo():
    with (
        patch("hypergolic.git.log.git_repo_root", return_value=Path("/r")),
        patch("hypergolic.git.log.run_git_command", return_value=_ok()),
    ):
        get_git_log()


# ── get_git_commit_detail ───────────────────────────────────────────


def test_commit_detail_default_repo():
    sep = "\x1f"
    log_out = sep.join(["h", "s", "a", "d", "m"])
    with (
        patch("hypergolic.git.log.git_repo_root", return_value=Path("/r")),
        patch("hypergolic.git.log.run_git_command", return_value=_ok(log_out)),
    ):
        get_git_commit_detail("h")
