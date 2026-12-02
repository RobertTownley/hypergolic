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


def test_get_git_status_reports_untracked_as_added_with_line_count():
    def fake_git(*args, cwd):
        outputs = {
            ("diff", "--name-status"): "M\told.py\n",
            ("diff", "--numstat"): "2\t1\told.py\n",
            ("ls-files", "--others"): "new.py\nblob.bin\n",
            ("diff", "--no-index"): {
                "new.py": "3\t0\tnew.py\n",
                "blob.bin": "-\t-\tblob.bin\n",
            }.get(args[-1], ""),
        }
        out = outputs.get(args[:2], "")
        return subprocess.CompletedProcess([], 0, stdout=out, stderr="")

    with (
        patch("hypergolic.git.status.merge_base", return_value="abc"),
        patch("hypergolic.git.status.run_git_command", side_effect=fake_git),
        patch("hypergolic.git.changes.run_git_command", side_effect=fake_git),
    ):
        status = get_git_status(Path("/r"), base_branch="main")

    by_path = {c.path: (c.status, c.additions, c.deletions) for c in status.all_changes}
    assert by_path == {
        "blob.bin": ("A", 0, 0),
        "new.py": ("A", 3, 0),
        "old.py": ("M", 2, 1),
    }
