"""Tests for hypergolic.files.tree."""

import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from hypergolic.files.tree import (
    _dir_aggregate_status,
    _is_ignored,
    build_file_tree,
    get_repo_root,
)

TREE = "hypergolic.files.tree"


def _run(stdout: str = "", returncode: int = 0) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], returncode, stdout=stdout)


@pytest.fixture
def mock_run():
    with patch(f"{TREE}.subprocess.run") as m:
        yield m


# ── _is_ignored ───────────────────────────────────────────────────


@pytest.mark.parametrize(
    "rel,ignored,expected",
    [
        ("dist", {"dist"}, True),
        ("dist/bundle.js", {"dist"}, True),
        ("src/app.py", {"dist"}, False),
        ("distribute", {"dist"}, False),
    ],
    ids=["exact", "child", "unrelated", "prefix-not-a-match"],
)
def test_is_ignored(rel, ignored, expected):
    assert _is_ignored(rel, ignored) is expected


# ── _dir_aggregate_status ─────────────────────────────────────────────


@pytest.mark.parametrize(
    "status_map,expected",
    [
        ({}, None),
        ({"src/a.py": "M"}, "M"),
        ({"src/a.py": "MM"}, "M"),
        ({"src/a.py": "AM"}, "M"),
        ({"src/a.py": "A"}, "A"),
        ({"src/a.py": "??"}, "??"),
        ({"src/a.py": "D"}, "D"),
    ],
    ids=["no-children", "modified", "MM", "AM", "added", "untracked", "fallthrough"],
)
def test_dir_aggregate_status(status_map, expected):
    assert _dir_aggregate_status("src", status_map) == expected


# ── _git_status_map ────────────────────────────────────────────────


# ── _git_ignored_set ───────────────────────────────────────────────


# ── _build_tree ──────────────────────────────────────────────────


# ── build_file_tree / get_repo_root ────────────────────────────────────


def test_build_file_tree_falls_back_to_git_repo_root(mock_run):
    mock_run.return_value = _run()
    with (
        patch(f"{TREE}.git_repo_root", return_value=Path("/fake")),
        patch(f"{TREE}._build_tree", return_value=[]) as m,
    ):
        build_file_tree()
    m.assert_called_once()


def test_get_repo_root_returns_provided_path():
    assert get_repo_root(Path("/a/b")) == "/a/b"


def test_get_repo_root_falls_back_to_git_repo_root():
    with patch(f"{TREE}.git_repo_root", return_value=Path("/repo")):
        assert get_repo_root() == "/repo"
