from __future__ import annotations

import subprocess
from pathlib import Path

from hypergolic.git.archive import (
    archive_branch,
    archive_ref_name,
    archive_sha,
    drop_archive,
)
from hypergolic.git.sandbox_repo import delete_hypergolic_ref, hypergolic_ref


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def _repo(tmp_path: Path) -> tuple[Path, str]:
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "c")
    return tmp_path, _git(tmp_path, "rev-parse", "HEAD")


def _refs(repo: Path, prefix: str) -> list[str]:
    return _git(repo, "for-each-ref", "--format=%(refname)", prefix).split()


def test_deleting_a_ref_for_a_session_archives_its_tip_first(tmp_path):
    repo, sha = _repo(tmp_path)
    _git(repo, "update-ref", hypergolic_ref("proj", "main-C1"), sha)
    delete_hypergolic_ref(repo, "proj", "main-C1", archive_for="C1")
    assert _refs(repo, "refs/hypergolic/proj/") == []
    assert _git(repo, "rev-parse", archive_ref_name("C1", "branch/main-C1")) == sha


def test_archiving_a_missing_ref_is_a_no_op(tmp_path):
    repo, _ = _repo(tmp_path)
    archive_branch(repo, "C1", hypergolic_ref("proj", "gone"), "gone")
    assert _refs(repo, "refs/hypergolic/archive/") == []


def test_drop_archive_removes_only_that_sessions_refs(tmp_path):
    repo, sha = _repo(tmp_path)
    archive_sha(repo, "S1", "start", sha)
    archive_sha(repo, "S1", "candidate-abc", sha)
    archive_sha(repo, "S10", "start", sha)
    drop_archive(repo, "S1")
    assert _refs(repo, "refs/hypergolic/archive/") == [archive_ref_name("S10", "start")]


def test_keep_first_leaves_an_existing_archive_alone(tmp_path):
    repo, first = _repo(tmp_path)
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "d")
    archive_sha(repo, "S1", "start", first, keep_first=True)
    archive_sha(repo, "S1", "start", _git(repo, "rev-parse", "HEAD"), keep_first=True)
    assert _git(repo, "rev-parse", archive_ref_name("S1", "start")) == first
