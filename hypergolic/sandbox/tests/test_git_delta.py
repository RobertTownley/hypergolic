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
