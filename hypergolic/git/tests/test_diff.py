"""Tests for git/diff.py."""

import subprocess
from pathlib import Path
from unittest.mock import patch

from hypergolic.git.diff import get_git_diff


# ── _is_tracked ─────────────────────────────────────────────────────


# ── get_git_diff ────────────────────────────────────────────────────


def test_get_git_diff_default_repo():
    with (
        patch("hypergolic.git.diff.git_repo_root", return_value=Path("/r")),
        patch("hypergolic.git.diff.run_git_command") as mock,
    ):
        mock.return_value = subprocess.CompletedProcess([], 0, stdout="", stderr="")
        get_git_diff(None, False)
