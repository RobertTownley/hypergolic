"""Dispatch a reviewer subagent to critique the session's in-progress work.

The ``review`` tool assembles a review request — full commit messages,
diffstat, optional caller-supplied context, any prior blocking findings
from this session, and the full diff (excluding lock/generated files) —
then dispatches a ``reviewer``-role subagent. ``repo`` selects which of
the session's repos is reviewed:

- ``app`` (default): the session branch vs its base.
- ``harness``: the /harness clone's session branch vs the harness main.

Validation (all run before dispatch, so a bad review attempt never creates
a child session):

- The current session must have a workspace and a base branch.
- The selected workspace must be clean (checked inside the sandbox) — the
  reviewer needs to see committed work; in-progress merges are rejected too.
- There must be at least one commit to review.
"""
from __future__ import annotations

import asyncio
import logging
from collections import OrderedDict
from functools import partial
from pathlib import Path
from typing import Literal

from pydantic import Field

from hypergolic.commands.argv import positional
from hypergolic.contrib.roles.review import Finding, parse_review
from hypergolic.contrib.tools.diff_format import (
    EXCLUDED_NOTE,
    EXCLUDED_PATHSPECS,
    fetch_diff_instruction,
)
from hypergolic.contrib.tools.dispatch import DISPATCH_PROMPT
from hypergolic.git.commands import git_checked
from hypergolic.git.harness_repo import (
    harness_base_branch,
    harness_session_branch,
    harness_workspace_path,
)
from hypergolic.harness.app.state import get_app
from hypergolic.harness.primitives.approval import always
from hypergolic.harness.primitives.eval_behavior import always_execute
from hypergolic.harness.primitives.results import InputSchema, ToolResult
from hypergolic.harness.primitives.tool import Tool, ToolContext
from hypergolic.tools import guaranteed_output

logger = logging.getLogger(__name__)

REVIEW_REQUEST_HEADER = (
    "Review the committed work on this branch against its base."
)

ReviewRepo = Literal["app", "harness"]

_WORKDIRS: dict[ReviewRepo, str] = {
    "app": "/app", "harness": "/harness",
}

_MAX_PRIOR_ENTRIES = 256
_prior_blocking: OrderedDict[tuple[str, ReviewRepo], list[Finding]] = OrderedDict()


def _record_prior(key: tuple[str, ReviewRepo], findings: list[Finding]) -> None:
    if not findings:
        _prior_blocking.pop(key, None)
        return
    _prior_blocking[key] = list(findings)
    _prior_blocking.move_to_end(key)
    while len(_prior_blocking) > _MAX_PRIOR_ENTRIES:
        _prior_blocking.popitem(last=False)


class ReviewInput(InputSchema):
    context: str = Field(
        default="",
        description=(
            "Intent + focus areas; the reviewer sees only commits + diff"
        ),
    )
    repo: ReviewRepo = Field(
        default="app",
        description=(
            "Which repo's committed work to review: the project work in "
            "/app (default) or your /harness config edits"
        ),
    )


class _ReviewNotReadyError(Exception):
    pass


_git = partial(git_checked, error=_ReviewNotReadyError)


def _tail_sections(
    context: str,
    commits: str,
    stat: str,
    diff: str,
    lockfile_only_instruction: str,
    *,
    prior_blocking: list[Finding] | None = None,
) -> list[str]:
    """Prior findings/context/commits/stat/diff sections shared by every request."""
    sections = []
    if prior_blocking:
        bullets = "\n".join(f"- `{f.location}`: {f.issue}" for f in prior_blocking)
        sections.append(
            "## Prior review findings\n\n"
            "A prior review in this session requested changes for these blocking issues. "
            f"Verify each is resolved in the current diff:\n\n{bullets}"
        )
    if context.strip():
        sections.append(f"## Context from the requesting agent\n\n{context.strip()}")
    sections.append(f"## Commits\n\n```\n{commits.strip()}\n```")
    sections.append(f"## Changed files\n\n```\n{stat.strip()}\n```")
    if diff.strip():
        sections.append(f"## Diff\n\n{EXCLUDED_NOTE}\n\n```diff\n{diff}\n```")
    else:
        sections.append(f"## Diff\n\n{lockfile_only_instruction}")
    return sections


async def _base_rev(
    session, base_branch: str, workspace_path: Path,
) -> tuple[str, str]:
    """Revision naming the base inside the session's repo.

    The session's clone has no local branch for its base — fetch the
    host-side base ref (branch or refs/hypergolic parent tip) into the
    clone's FETCH_HEAD first.
    """
    from hypergolic.git.parent_land import visible_base
    from hypergolic.git.sandbox_integrate import SandboxGitError, base_ref_for

    project = get_app().find_project(session.project_id)
    if project is None:
        raise _ReviewNotReadyError(f"Unknown project {session.project_id!r}.")
    if session.conducted_by:
        source_ref = f"refs/heads/{visible_base(session) or base_branch}"
        await _git(workspace_path, "fetch", "--quiet", "origin", source_ref)
        return "FETCH_HEAD", source_ref
    try:
        base_ref = await base_ref_for(session, project)
    except SandboxGitError as exc:
        raise _ReviewNotReadyError(str(exc)) from None
    await _git(workspace_path, "fetch", "--quiet", "origin", base_ref)
    return "FETCH_HEAD", base_ref


async def _build_review_request(
    *,
    session,
    base_branch: str,
    workspace_branch: str,
    workspace_path: Path,
    context: str,
    prior_blocking: list[Finding] | None = None,
) -> str:
    base_rev, base_ref = await _base_rev(session, base_branch, workspace_path)
    # The in-container checkout carries the base branch's *name*, so revs
    # are HEAD-relative; *workspace_branch* is the session's host-side label.
    span = f"{base_rev}...HEAD"
    commit_span = f"{base_rev}..HEAD"
    # What the *reviewer* runs in its own clone (cut from this branch's tip):
    # fetch the base from the host repo, then diff against HEAD.
    reader_span = "FETCH_HEAD...HEAD"
    reader_pre = f"git fetch origin {base_ref}"

    ahead = await _git(workspace_path, "rev-list", "--count", commit_span)
    if not int(ahead.strip() or 0):
        raise _ReviewNotReadyError(
            f"No commits on `{workspace_branch}` beyond `{base_branch}` yet — "
            "commit your work before requesting a review. (Committed to "
            "/harness instead? Pass `--repo harness`.)"
        )

    commits = await _git(workspace_path, "log", "--format=%h %B", commit_span)
    stat = await _git(workspace_path, "diff", "--stat", span)
    diff = await _git(workspace_path, "diff", span, "--", ".", *EXCLUDED_PATHSPECS)

    sections = [
        REVIEW_REQUEST_HEADER,
        f"- Branch: `{workspace_branch}`\n- Base: `{base_branch}`",
    ]
    sections += _tail_sections(
        context, commits, stat, diff,
        fetch_diff_instruction(reader_span, pre_command=reader_pre),
        prior_blocking=prior_blocking,
    )
    return "\n\n".join(sections)


async def _build_harness_request(
    *,
    session,
    context: str,
    prior_blocking: list[Finding] | None = None,
) -> str:
    base = await asyncio.to_thread(harness_base_branch)
    if base is None:
        raise _ReviewNotReadyError(
            "The harness repo is unusable (detached HEAD or no commits); "
            "there is no /harness clone to review."
        )
    path = harness_workspace_path(session.id)
    if not (path / ".git").exists():
        raise _ReviewNotReadyError("This session has no /harness clone.")
    branch = harness_session_branch(session.live_branch())

    await _git(path, "fetch", "--quiet", "origin", f"refs/heads/{base}")
    ahead = await _git(path, "rev-list", "--count", "FETCH_HEAD..HEAD")
    if not int(ahead.strip() or 0):
        raise _ReviewNotReadyError(
            f"No /harness commits on `{branch}` beyond `{base}` yet — "
            "commit your work before requesting a review."
        )

    commits = await _git(path, "log", "--format=%h %B", "FETCH_HEAD..HEAD")
    stat = await _git(path, "diff", "--stat", "FETCH_HEAD...HEAD")
    diff = await _git(path, "diff", "FETCH_HEAD...HEAD", "--", ".",
                      *EXCLUDED_PATHSPECS)

    # Checkpoint the commits so the reviewer can fetch them from its own
    # /harness clone (which sits at the harness base).
    ref = await _checkpoint_for_reviewer(session, "harness")
    sections = [
        "Review the committed Hypergolic-config work on this session's "
        "/harness branch against the harness main.",
        f"- Branch: `{branch}`\n- Base: `{base}` (the harness repo, not the "
        "project)\n- Your own /harness checkout sits at the base — read "
        "files there for surrounding context.",
    ]
    sections += _tail_sections(
        context, commits, stat, diff,
        fetch_diff_instruction(
            "HEAD...FETCH_HEAD",
            pre_command=f"cd /harness && git fetch origin {ref}",
        ),
        prior_blocking=prior_blocking,
    )
    return "\n\n".join(sections)


async def _checkpoint_for_reviewer(session, repo: str) -> str:
    from hypergolic.git.sandbox_integrate import (
        SandboxGitError,
        refresh_slot_ref,
        slot_for,
    )

    project = get_app().find_project(session.project_id)
    assert project is not None
    try:
        return await refresh_slot_ref(
            session, project, await asyncio.to_thread(slot_for, session, project, repo),
        )
    except SandboxGitError as exc:
        raise _ReviewNotReadyError(str(exc)) from None


async def _handle_review(inp: ReviewInput, ctx: ToolContext) -> ToolResult:
    from hypergolic.dispatch.runner import dispatch
    from hypergolic.git.sandbox_integrate import (
        SandboxGitError,
        assert_sandbox_workspace_clean,
    )

    session = ctx.session

    project = get_app().find_project(session.project_id)
    if project is None:
        return ToolResult.text(
            f"Unknown project {session.project_id!r}.",
            is_error=True,
        )
    try:
        await assert_sandbox_workspace_clean(
            session, project, workdir=_WORKDIRS[inp.repo],
        )
    except SandboxGitError as exc:
        return ToolResult.text(f"Cannot review a dirty workspace. {exc}", is_error=True)

    key = (session.id, inp.repo)
    prior = _prior_blocking.get(key)
    try:
        if inp.repo == "harness":
            prompt_text = await _build_harness_request(
                session=session, context=inp.context, prior_blocking=prior,
            )
        else:
            prompt_text = await _build_review_request(
                session=session,
                base_branch=session.base_branch,
                workspace_branch=session.live_branch(),
                workspace_path=Path(session.workspace_path),
                context=inp.context,
                prior_blocking=prior,
            )
    except _ReviewNotReadyError as exc:
        return ToolResult.text(str(exc), is_error=True)

    result = await dispatch(
        parent_session_id=session.id,
        content_blocks=[{"type": "text", "text": prompt_text}],
        dispatch_prompt=DISPATCH_PROMPT,
        broadcast=ctx.broadcast,
        role="reviewer",
    )

    if result.outcome == "success":
        review = parse_review(result.output)
        if review is not None:
            if review.verdict == "request_changes":
                _record_prior(key, review.blocking)
            else:
                _prior_blocking.pop(key, None)
        text = review.render() if review else result.conclusion
        guaranteed_output.post(session.id, text)
        return ToolResult.text(text)
    return ToolResult.text(
        f"Review dispatch {result.outcome}: {result.conclusion}",
        is_error=True,
    )


ReviewTool = Tool(
    id="review",
    tags=["code-review", "critique", "feedback", "self-review", "quality", "diff"],
    name="Review",
    description=(
        "Critique committed work vs base: /app branch (default) or /harness "
        "edits. Needs a clean workspace"
    ),
    input_schema=ReviewInput,
    argv=positional(joined="context", values={"repo"}),
    usage="review [--repo app|harness] [context...]",
    run=_handle_review,
    eval_behavior=always_execute,
    approval=always("ALLOW"),
)


__all__ = ["ReviewTool"]
