"""How far a host branch is from GitHub's copy, as of the host's last fetch."""
from __future__ import annotations

from pathlib import Path

from hypergolic.git.commands import async_run_git_command


async def behind_ahead(cwd: Path, ref: str, upstream: str) -> tuple[int, int] | None:
    """(behind, ahead) of *ref* vs *upstream*; None when either is missing."""
    r = await async_run_git_command(
        "rev-list", "--left-right", "--count", f"{upstream}...{ref}", cwd=cwd,
    )
    counts = r.stdout.split()
    if r.returncode != 0 or len(counts) != 2:
        return None
    return int(counts[0]), int(counts[1])


async def drift_note(cwd: Path, branch: str) -> str:
    """One line on host `<branch>` vs GitHub's, or "" when in step / unknown."""
    counts = await behind_ahead(cwd, f"refs/heads/{branch}", f"refs/remotes/origin/{branch}")
    if not counts or counts == (0, 0):
        return ""
    behind, ahead = counts
    if behind and ahead:
        return (f"Host `{branch}` has diverged from GitHub's ({ahead} ahead, {behind} behind); "
                f"the user must reconcile it, git_sync won't.")
    if behind:
        return (f"Host `{branch}` is behind GitHub's by {behind} (`upstream/{branch}` in the sandbox); "
                f"run git_sync before landing to keep the gate diff to your work.")
    return f"Host `{branch}` is {ahead} ahead of GitHub's (unpushed local commits)."


async def base_behind_note(cwd: Path, branch: str, base: str) -> str:
    """Warn when host `<branch>` lacks commits on GitHub's `<base>`: CI tests the
    PR merged with them, so conflicts (e.g. two migration heads) surface there.
    Refreshes GitHub's `<base>` first; best-effort, "" when unknown or current."""
    await async_run_git_command("fetch", "--quiet", "origin", base, cwd=cwd)
    counts = await behind_ahead(cwd, f"refs/heads/{branch}", f"refs/remotes/origin/{base}")
    if not counts or not counts[0]:
        return ""
    return (f"Heads-up: `{branch}` is behind GitHub's `{base}` by {counts[0]}. "
            f"CI runs on the merge with those commits; to test that first, `git_fetch`, "
            f"then `git fetch && git merge upstream/{base}` in the sandbox, land, and publish again.")
