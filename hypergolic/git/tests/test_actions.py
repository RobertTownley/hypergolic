"""Tests for git/actions.py."""

import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from hypergolic.git.actions import (
    git_discard,
    git_stage,
    git_unstage,
)


def _ok(stdout=""):
    return subprocess.CompletedProcess([], 0, stdout=stdout, stderr="")


# ── git_stage / git_unstage ─────────────────────────────────────────


# ── git_discard ────────────────────────────────────────────────────


# ── default repo fallbacks ──────────────────────────────────────────


@pytest.mark.parametrize("action", [
    lambda: git_stage(["x"]),
    lambda: git_unstage(["x"]),
    lambda: git_discard(["x"]),
], ids=["stage", "unstage", "discard"])
def test_default_repo_fallback(action):
    with (
        patch("hypergolic.git.actions.git_repo_root", return_value=Path("/r")),
        patch("hypergolic.git.actions.run_git_command", return_value=_ok("main\n")),
    ):
        action()
