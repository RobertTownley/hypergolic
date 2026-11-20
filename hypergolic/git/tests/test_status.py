"""Tests for git/status.py."""

import subprocess
from pathlib import Path
from unittest.mock import patch


from hypergolic.git.status import get_git_status


# ── _parse_numstat ─────────────────────────────────────────────────


# ── get_git_status ─────────────────────────────────────────────────


def test_get_git_status_default_repo():
    with (
        patch("hypergolic.git.status.git_repo_root", return_value=Path("/r")),
        patch("hypergolic.git.status.run_git_command") as mock,
    ):
        mock.return_value = subprocess.CompletedProcess([], 0, stdout="", stderr="")
        get_git_status()
