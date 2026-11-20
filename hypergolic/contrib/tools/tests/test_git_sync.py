"""`git_sync`: fast-forward a host branch to origin, refusing anything else."""
from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from hypergolic.commands.argv import parser_for
from hypergolic.contrib.tools.git_sync import GitSyncInput, git_sync_tool
from hypergolic.harness.primitives.eval_behavior import always_conduct
from hypergolic.harness.primitives.tool import ToolContext
from tests._factories import invoke, build_session
from tests.helpers.git import commit_file, run_git

pytestmark = pytest.mark.timeout(15)


def _host_of(origin: Path, tmp_path: Path) -> Path:
    host = tmp_path / "host"
    subprocess.run(["git", "clone", "--quiet", str(origin), str(host)], check=True, capture_output=True)
    return host


def _ctx(host: Path) -> ToolContext:
    return ToolContext(
        session=build_session(project_path=str(host)), broadcast=AsyncMock(), tool_id="git_sync",
    )


def _sha(repo: Path, rev: str = "main") -> str:
    return run_git(repo, "rev-parse", rev).stdout.strip()


async def _sync(host: Path):
    return await invoke(git_sync_tool, GitSyncInput(), _ctx(host))


def test_branch_is_positional_and_eval_conducts_it():
    parse = parser_for(git_sync_tool.argv, GitSyncInput)
    assert parse(["release"]) == GitSyncInput(branch="release")
    assert parse([]) == GitSyncInput()
    assert git_sync_tool.eval_behavior is always_conduct


async def test_fast_forwards_a_lagging_checked_out_branch(repo, tmp_path):
    host = _host_of(repo, tmp_path)
    commit_file(repo, "a.txt", "a\n", "upstream work")

    result = await _sync(host)

    assert not result.is_error
    assert _sha(host) == _sha(repo)
    assert "(+1 commits)" in result.content[0]["text"]
    assert (await _sync(host)).content[0]["text"].startswith("`main` is already at origin")


async def test_refuses_when_host_has_diverged(repo, tmp_path):
    host = _host_of(repo, tmp_path)
    commit_file(repo, "a.txt", "a\n", "upstream work")
    commit_file(host, "b.txt", "b\n", "local work")
    before = _sha(host)

    result = await _sync(host)

    assert result.is_error and "not a fast-forward" in result.content[0]["text"]
    assert _sha(host) == before


async def test_refuses_a_dirty_checkout(repo, tmp_path):
    host = _host_of(repo, tmp_path)
    commit_file(repo, "a.txt", "a\n", "upstream work")
    (host / "README.md").write_text("edited\n")
    before = _sha(host)

    result = await _sync(host)

    assert result.is_error and "uncommitted changes" in result.content[0]["text"]
    assert _sha(host) == before
