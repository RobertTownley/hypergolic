"""Sync git state between GitHub, the host repo, and the session sandbox.

The sandbox fetches only from the host repo's gitdir: ``origin/<b>`` is the
host's local branch, ``upstream/<b>`` the host's last-fetched GitHub copy.
GitHub-only state (PR branches, moved main) is invisible until the host
fetches it. `git_fetch` hydrates the host repo (fetch-only, safe) and reports
host-vs-GitHub drift on the session's base; a land push to a same-named branch
then roots the host branch at the fetched ref. `git_sync` fast-forwards a host
branch that lags GitHub, so gate diffs stop including commits already merged
there. `pull_request` is the way back.
"""
from __future__ import annotations

from pathlib import Path

from pydantic import Field

from hypergolic.commands.argv import positional
from hypergolic.contrib.tools.git_drift import drift_note
from hypergolic.gates.candidate import is_ancestor, resolve_branch
from hypergolic.git.commands import async_run_git_command
from hypergolic.git.integrate import advance_branch, worktree_checked_out_on
from hypergolic.harness.primitives import InputSchema, Tool, ToolContext, ToolResult
from hypergolic.harness.primitives.approval import always
from hypergolic.harness.primitives.eval_behavior import always_conduct


class GitFetchInput(InputSchema):
    pr: int | None = Field(
        default=None,
        description="Also fetch this PR's head to refs/remotes/pr/<n>",
    )


async def _run_git_fetch(inp: GitFetchInput, ctx: ToolContext) -> ToolResult:
    cwd = Path(ctx.session.project_path)
    args = ["fetch", "--prune", "origin"]
    if inp.pr is not None:
        # An explicit refspec replaces origin's configured one; keep heads too.
        args += ["+refs/heads/*:refs/remotes/origin/*",
                 f"+refs/pull/{inp.pr}/head:refs/remotes/pr/{inp.pr}"]
    result = await async_run_git_command(*args, cwd=cwd)
    if result.returncode != 0:
        return ToolResult.text(is_error=True, text=f"Host fetch failed:\n{result.stderr.strip()}")
    lines = ["Host repo fetched from GitHub; `git fetch` in the sandbox now shows its "
             "branches as `upstream/<b>`."]
    if inp.pr is not None:
        lines.append(f"PR head: `pr/{inp.pr}`.")
    if drift := await drift_note(cwd, ctx.session.base_branch):
        lines.append(drift)
    return ToolResult.text("\n".join(lines))


git_fetch_tool = Tool(
    id="git_fetch",
    name="Git Fetch (host)",
    description=(
        "Fetch GitHub state into the host repo; the sandbox then sees it as `upstream/<b>` "
        "(and `pr/<n>`) and gets told how far the user's base branch lags. Fetch-only; "
        "never touches worktrees or local branches"
    ),
    tags=[
        "fetch", "hydrate", "remote", "github", "pr-branch", "pull",
        "sync", "origin", "unknown-ref", "checkout-pr",
    ],
    input_schema=GitFetchInput,
    argv=positional(values={"pr"}),
    usage="git_fetch [--pr N]",
    run=_run_git_fetch,
    approval=always("ALLOW"),
    eval_behavior=always_conduct,
    timeout=300,
    requires_worktree=True,
)


class GitSyncInput(InputSchema):
    branch: str = Field(default="main", description="Host branch to fast-forward to origin/<branch>")


def _fail(text: str) -> ToolResult:
    return ToolResult.text(is_error=True, text=text)


async def _run_git_sync(inp: GitSyncInput, ctx: ToolContext) -> ToolResult:
    cwd = Path(ctx.session.project_path)
    b = inp.branch

    fetch = await async_run_git_command("fetch", "--prune", "origin", cwd=cwd)
    if fetch.returncode != 0:
        return _fail(f"Host fetch failed:\n{fetch.stderr.strip()}")
    rp = await async_run_git_command("rev-parse", "--verify", "-q", f"refs/remotes/origin/{b}", cwd=cwd)
    new = rp.stdout.strip()
    if rp.returncode != 0 or not new:
        return _fail(f"`refs/remotes/origin/{b}` does not exist on the host after fetch.")
    old = await resolve_branch(cwd, b)
    if old == new:
        return ToolResult.text(f"`{b}` is already at origin ({new[:12]}).")
    if old is not None and not await is_ancestor(cwd, old, new):
        return _fail(
            f"`{b}` ({old[:12]}) is not an ancestor of origin/{b} ({new[:12]}); "
            "not a fast-forward. Refusing to move the host ref."
        )

    wt = await worktree_checked_out_on(b, cwd)
    if wt is not None:
        st = await async_run_git_command("status", "--porcelain", "--untracked-files=no", cwd=wt)
        if st.stdout.strip():
            return _fail(f"`{b}` is checked out in `{wt}` with uncommitted changes. Refusing.")

    ok, err = await advance_branch(base_branch=b, old_base_sha=old or "", new_commit=new, cwd=cwd)
    if not ok:
        return _fail(f"Fast-forward failed:\n{err}")

    count = await async_run_git_command("rev-list", "--count", f"{old}..{new}" if old else new, cwd=cwd)
    how = f"merge --ff-only in `{wt}`" if wt else "update-ref"
    was = old[:12] if old else "(absent)"
    return ToolResult.text(f"`{b}`: {was} -> {new[:12]} (+{count.stdout.strip()} commits) via {how}.")


git_sync_tool = Tool(
    id="git_sync",
    name="Git Sync (host)",
    description=(
        "Fetch origin and fast-forward the session project's host branch to origin/<branch>. "
        "Refuses non-fast-forward moves and dirty checked-out worktrees. Shrinks land-gate "
        "diffs when the host branch lags GitHub"
    ),
    tags=[
        "sync", "fast-forward", "main", "upstream", "origin", "github",
        "behind", "stale", "gate-diff", "update-ref", "pull", "catch-up",
    ],
    input_schema=GitSyncInput,
    argv=positional("branch"),
    usage="git_sync [branch]",
    run=_run_git_sync,
    approval=always("ALLOW"),
    eval_behavior=always_conduct,
    timeout=300,
    requires_worktree=True,
)


__all__ = ["git_fetch_tool", "git_sync_tool"]
