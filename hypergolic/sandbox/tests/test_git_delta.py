import subprocess
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from hypergolic.sandbox.manager.types import ExecResult
from hypergolic.sandbox.tool import git_delta


@pytest.mark.asyncio
async def test_snapshot_and_diff_skip_when_sandbox_not_running(monkeypatch):
    monkeypatch.setattr(git_delta.sandbox_rows, "get", AsyncMock(return_value=None))
    exec_mock = AsyncMock()
    monkeypatch.setattr(git_delta, "exec_in_sandbox", exec_mock)

    assert await git_delta.snapshot_sandbox_repos("sess-1") is None
    assert await git_delta.diff_sandbox_repos("sess-1", None) is None
    exec_mock.assert_not_called()


@pytest.mark.asyncio
async def test_snapshot_and_diff_fail_open_on_exec_error(monkeypatch):
    running = MagicMock(status="running")
    monkeypatch.setattr(git_delta.sandbox_rows, "get", AsyncMock(return_value=running))
    monkeypatch.setattr(git_delta, "exec_in_sandbox", AsyncMock(side_effect=RuntimeError("boom")))

    assert await git_delta.snapshot_sandbox_repos("sess-1") is None
    assert await git_delta.diff_sandbox_repos("sess-1", None) is None


@pytest.mark.asyncio
async def test_snapshot_and_diff_parse_exec_stdout(monkeypatch):
    running = MagicMock(status="running")
    monkeypatch.setattr(git_delta.sandbox_rows, "get", AsyncMock(return_value=running))
    exec_mock = AsyncMock(return_value=ExecResult(stdout="app\tabc\tdef\n", stderr="", returncode=0))
    monkeypatch.setattr(git_delta, "exec_in_sandbox", exec_mock)
    snap = await git_delta.snapshot_sandbox_repos("sess-1")
    assert snap == {"app": git_delta.RepoSnapshot(head="abc", tree="def")}
    assert exec_mock.call_args.kwargs["sandbox"] is running
    assert exec_mock.call_args.kwargs["measure_cpu"] is False


def _git(repo: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return res.stdout.strip()


def _bash(script: str) -> str:
    res = subprocess.run(["bash", "-c", script], check=True, capture_output=True, text=True)
    return res.stdout


def test_snapshot_and_diff_scripts_clean_and_dirty_worktree(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")

    repos = (("app", str(repo)),)
    unborn = git_delta.parse_snapshot_output(_bash(git_delta.build_snapshot_script(repos)))
    assert unborn["app"] == git_delta.RepoSnapshot(head="", tree=git_delta.EMPTY_TREE_SHA)

    (repo / "hello.txt").write_text("v1\n")
    _git(repo, "add", "hello.txt")
    _git(repo, "commit", "-m", "initial")

    expected_head = _git(repo, "rev-parse", "HEAD")
    expected_tree = _git(repo, "rev-parse", "HEAD^{tree}")
    clean = git_delta.parse_snapshot_output(_bash(git_delta.build_snapshot_script(repos)))
    assert clean["app"] == git_delta.RepoSnapshot(head=expected_head, tree=expected_tree)
    assert git_delta.parse_diff_output(_bash(git_delta.build_diff_script(clean, repos))) is None

    (repo / "hello.txt").write_text("v2\n")
    (repo / "untracked.txt").write_text("new\n")
    delta = git_delta.parse_diff_output(_bash(git_delta.build_diff_script(clean, repos)))
    assert delta is not None
    paths = {f["path"]: f["status"] for f in delta["repos"][0]["files"]}
    assert paths == {"hello.txt": "M", "untracked.txt": "A"}
