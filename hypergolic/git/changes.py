"""Inline changes payload: per-file patches honoring the diff-mode toggle."""

from pathlib import Path
from typing import Literal

from hypergolic.git.commands import merge_base, run_git_command
from hypergolic.git.review import collect_changed_files
from hypergolic.git.schemas import GitChangesResponse, ReviewFile


def untracked_paths(repo: Path) -> list[str]:
    out = run_git_command("ls-files", "--others", "--exclude-standard", "-z", cwd=repo)
    return [p for p in out.stdout.split("\0") if p]


def worktree_line_counts(repo: Path) -> dict[str, int]:
    out = run_git_command(
        "grep", "--untracked", "--no-color", "-I", "-z", "-c", "-e", "", cwd=repo,
    ).stdout
    counts: dict[str, int] = {}
    for line in out.split("\n"):
        path, _, n = line.partition("\0")
        if n.isdigit():
            counts[path] = int(n)
    return counts


def _untracked_file(repo: Path, path: str, additions: int) -> ReviewFile:
    # --no-index exits 1 when files differ; that's the normal case here.
    patch = run_git_command(
        "diff", "--no-index", "--", "/dev/null", path, cwd=repo,
    ).stdout
    return ReviewFile(
        path=path, status="A", additions=additions, deletions=0, patch=patch,
    )


def get_git_changes(
    repo: Path,
    mode: Literal["all", "uncommitted"],
    base_branch: str | None,
    *,
    session_id: str = "",
) -> GitChangesResponse:
    if mode == "all" and base_branch:
        base = merge_base(repo, base_branch) or base_branch
    else:
        base = "HEAD"
    files = collect_changed_files(repo, base)
    seen = {f.path for f in files}
    untracked = [p for p in untracked_paths(repo) if p not in seen]
    adds = worktree_line_counts(repo) if untracked else {}
    files += [_untracked_file(repo, p, adds.get(p, 0)) for p in untracked]
    files.sort(key=lambda f: f.path)
    return GitChangesResponse(session_id=session_id, files=files)
