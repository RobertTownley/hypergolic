"""Tests for hypergolic.sandbox.tool.git_delta (real git repos + async helpers)."""

from pathlib import Path
import subprocess
from unittest.mock import AsyncMock, MagicMock

import pytest

from hypergolic.sandbox.manager.types import ExecResult
from hypergolic.sandbox.tool import git_delta


def _git(repo: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True, capture_output=True, text=True,
    )
    return res.stdout.strip()


def _init_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-b", "main")
    _git(path, "config", "user.email", "test@example.com")
    _git(path, "config", "user.name", "Test")
    (path / "README.md").write_text("hello\nworld\n")
    _git(path, "add", "-A")
    _git(path, "commit", "-m", "initial")
    return path


def _run_bash(script: str) -> str:
    res = subprocess.run(["bash", "-c", script], check=True, capture_output=True, text=True)
    return res.stdout


def test_real_git_delta_isolates_turn_changes_on_dirty_repo(tmp_path: Path):
    app = _init_repo(tmp_path / "app")
    harness = _init_repo(tmp_path / "harness")
    repos = (("app", str(app)), ("harness", str(harness)))

    # Pre-existing dirty edit from an earlier turn — must NOT show up in this turn's delta.
    (app / "README.md").write_text("hello\nearlier turn\n")
    (app / "preexisting.txt").write_text("already here\n")

    before = git_delta.parse_snapshot_output(_run_bash(git_delta.build_snapshot_script(repos)))
    assert set(before) == {"app", "harness"}

    # No changes yet -> None.
    assert git_delta.parse_diff_output(_run_bash(git_delta.build_diff_script(before, repos))) is None

    # Now mutate both repos in this turn: modify + add in app, commit in harness.
    (app / "README.md").write_text("hello\nearlier turn\nthis turn\n")
    (app / "new_file.py").write_text("a = 1\nb = 2\n")
    (harness / "config.py").write_text("X = 1\n")
    _git(harness, "add", "-A")
    _git(harness, "commit", "-m", "add harness config")

    delta = git_delta.parse_diff_output(_run_bash(git_delta.build_diff_script(before, repos)))
    assert delta is not None
    by_repo = {r["repo"]: r for r in delta["repos"]}
    assert set(by_repo) == {"app", "harness"}

    app_files = {f["path"]: f for f in by_repo["app"]["files"]}
    assert set(app_files) == {"README.md", "new_file.py"}
    assert app_files["README.md"] == {"path": "README.md", "status": "M", "added": 1, "deleted": 0}
    assert app_files["new_file.py"] == {"path": "new_file.py", "status": "A", "added": 2, "deleted": 0}
    assert "preexisting.txt" not in app_files
    assert "+this turn" in by_repo["app"]["diff"]
    assert "commits" not in by_repo["app"]

    harness_entry = by_repo["harness"]
    assert harness_entry["files"] == [{"path": "config.py", "status": "A", "added": 1, "deleted": 0}]
    assert len(harness_entry["commits"]) == 1
    assert harness_entry["commits"][0]["subject"] == "add harness config"

    # Real git index must remain untouched (new_file.py still untracked).
    status = _git(app, "status", "--porcelain")
    assert "?? new_file.py" in status


def test_real_git_delta_only_reports_changed_repo(tmp_path: Path):
    app = _init_repo(tmp_path / "app")
    harness = _init_repo(tmp_path / "harness")
    repos = (("app", str(app)), ("harness", str(harness)))

    before = git_delta.parse_snapshot_output(_run_bash(git_delta.build_snapshot_script(repos)))
    (app / "README.md").unlink()

    delta = git_delta.parse_diff_output(_run_bash(git_delta.build_diff_script(before, repos)))
    assert delta is not None
    assert [r["repo"] for r in delta["repos"]] == ["app"]
    assert delta["repos"][0]["files"] == [{"path": "README.md", "status": "D", "added": 0, "deleted": 2}]


def test_real_git_delta_without_before_snapshot_diffs_against_head(tmp_path: Path):
    app = _init_repo(tmp_path / "app")
    repos = (("app", str(app)), ("harness", str(tmp_path / "missing-harness")))

    (app / "README.md").write_text("changed\n")
    delta = git_delta.parse_diff_output(_run_bash(git_delta.build_diff_script(None, repos)))
    assert delta is not None
    assert [r["repo"] for r in delta["repos"]] == ["app"]
    assert delta["repos"][0]["files"] == [{"path": "README.md", "status": "M", "added": 1, "deleted": 2}]


def test_real_git_delta_works_on_git_worktree(tmp_path: Path):
    origin = _init_repo(tmp_path / "origin")
    wt = tmp_path / "wt"
    _git(origin, "worktree", "add", "-b", "wt-branch", str(wt))
    repos = (("app", str(wt)),)

    before = git_delta.parse_snapshot_output(_run_bash(git_delta.build_snapshot_script(repos)))
    (wt / "wt_file.txt").write_text("inside worktree\n")
    delta = git_delta.parse_diff_output(_run_bash(git_delta.build_diff_script(before, repos)))
    assert delta is not None
    assert delta["repos"][0]["files"] == [{"path": "wt_file.txt", "status": "A", "added": 1, "deleted": 0}]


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
    monkeypatch.setattr(
        git_delta,
        "exec_in_sandbox",
        AsyncMock(return_value=ExecResult(stdout="app\tabc\tdef\n", stderr="", returncode=0)),
    )
    snap = await git_delta.snapshot_sandbox_repos("sess-1")
    assert snap == {"app": git_delta.RepoSnapshot(head="abc", tree="def")}
