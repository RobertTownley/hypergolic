from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from hypergolic.contrib.tools.review import (
    ReviewInput,
    ReviewRepo,
    ReviewTool,
)
from hypergolic.dispatch.state import DispatchResult
from hypergolic.git.sandbox_integrate import SandboxGitError
from hypergolic.harness.primitives.results import ToolResult
from hypergolic.harness.primitives.tool import ToolContext
from hypergolic.schemas import Session
from tests._factories import approval_of, build_session, invoke
from tests.conftest import make_project
from tests.helpers.git import FakeGit

_MOD = "hypergolic.contrib.tools.review"


async def _run(
    session: Session, context: str = "", repo: ReviewRepo = "app",
) -> ToolResult:
    ctx = ToolContext(session=session, broadcast=AsyncMock(), tool_id="review")
    return await invoke(ReviewTool, ReviewInput(context=context, repo=repo), ctx)


def _mock_dispatch(outcome: str = "success", conclusion: str = "LGTM"):
    return patch(
        "hypergolic.dispatch.runner.dispatch",
        new=AsyncMock(return_value=DispatchResult(
            outcome=outcome, conclusion=conclusion,
        )),
    )


def _prompt(mock_dispatch) -> str:
    return mock_dispatch.call_args[1]["content_blocks"][0]["text"]


def _git(
    *, ahead: str = "1", commits: str = "abc1234 feat: add feature",
    stat: str = " feature.py | 1 +", diff: str = "+print('hi')\n",
) -> FakeGit:
    return FakeGit({
        ("rev-list", "--count"): ahead,
        ("log",): commits,
        ("diff", "--stat"): stat,
        ("diff",): diff,
    })


@pytest.fixture
def clean():
    with patch(
        "hypergolic.git.sandbox_integrate.assert_sandbox_worktree_clean",
        new=AsyncMock(),
    ) as clean:
        yield clean


@pytest.fixture
def session(clean, monkeypatch) -> Session:
    make_project("proj-r", "P", "/tmp/p")
    monkeypatch.setattr(
        f"{_MOD}._base_rev", AsyncMock(return_value=("FETCH_HEAD", "refs/heads/main")),
    )
    monkeypatch.setattr(f"{_MOD}._git", _git())
    return build_session("R1", project_id="proj-r")


def test_review_tool_metadata():
    assert ReviewTool.id == "review"
    assert approval_of(ReviewTool) == "ALLOW"


async def test_review_fails_with_no_commits_beyond_base(session, monkeypatch):
    monkeypatch.setattr(f"{_MOD}._git", _git(ahead="0"))
    result = await _run(session)
    assert result.is_error
    assert "no commits" in result.content[0]["text"].lower()
    assert "--repo harness" in result.content[0]["text"]


async def test_review_fails_on_dirty_worktree(session, clean):
    clean.side_effect = SandboxGitError("uncommitted changes")
    result = await _run(session)
    assert result.is_error
    assert "dirty" in result.content[0]["text"].lower()


async def test_review_dispatches_reviewer_with_request(session):
    with _mock_dispatch() as mock_dispatch:
        result = await _run(session)

    assert not result.is_error
    assert result.content[0]["text"] == "LGTM"
    assert mock_dispatch.call_args[1]["role"] == "reviewer"
    assert "model_tier" not in mock_dispatch.call_args[1]
    prompt_text = _prompt(mock_dispatch)
    assert session.worktree_branch in prompt_text
    assert "feat: add feature" in prompt_text
    assert "feature.py" in prompt_text
    assert "print('hi')" in prompt_text
    assert "Context from the requesting agent" not in prompt_text


async def test_review_includes_caller_context(session):
    with _mock_dispatch() as mock_dispatch:
        await _run(session, context="Adds the feature; focus on error handling.")

    prompt_text = _prompt(mock_dispatch)
    assert "## Context from the requesting agent" in prompt_text
    assert "focus on error handling" in prompt_text


async def test_review_omits_oversized_diff(session, monkeypatch):
    monkeypatch.setattr(f"{_MOD}.MAX_INLINE_DIFF_CHARS", 100)
    monkeypatch.setattr(f"{_MOD}._git", _git(diff="+x = 1\n" * 100))

    with _mock_dispatch() as mock_dispatch:
        await _run(session)

    prompt_text = _prompt(mock_dispatch)
    assert "x = 1" not in prompt_text
    assert "Too large to inline" in prompt_text
    assert "git fetch origin refs/heads/main" in prompt_text
    assert "diff FETCH_HEAD...HEAD" in prompt_text


async def test_review_with_only_lockfile_changes_still_dispatches(session, monkeypatch):
    monkeypatch.setattr(
        f"{_MOD}._git", _git(commits="abc bump deps", stat=" uv.lock | 1 +", diff=""),
    )

    with _mock_dispatch() as mock_dispatch:
        result = await _run(session)

    assert not result.is_error
    prompt_text = _prompt(mock_dispatch)
    assert "bump deps" in prompt_text
    assert "uv.lock" in prompt_text
    assert "Only lock/generated files changed" in prompt_text


async def test_review_propagates_reviewer_failure(session):
    with _mock_dispatch(outcome="failure", conclusion="crashed"):
        result = await _run(session)

    assert result.is_error
    assert "crashed" in result.content[0]["text"]


async def test_review_repo_selects_workdir_for_clean_check(session, clean):
    build = AsyncMock(return_value="REQ")
    with patch(f"{_MOD}._build_harness_request", new=build), _mock_dispatch():
        result = await _run(session, repo="harness")
    assert not result.is_error
    assert clean.call_args[1]["workdir"] == "/harness"
    build.assert_awaited_once()
