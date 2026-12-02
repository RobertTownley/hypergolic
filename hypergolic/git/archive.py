from __future__ import annotations

from pathlib import Path

from hypergolic.git.commands import run_git_command

ARCHIVE_PREFIX = "refs/hypergolic/archive"


def archive_ref_name(session_id: str, name: str) -> str:
    return f"{ARCHIVE_PREFIX}/{session_id}/{name}"


NO_REF = "0" * 40


def archive_sha(
    project_path: str | Path, session_id: str, name: str, sha: str, *, keep_first: bool = False,
) -> None:
    old = [NO_REF] if keep_first else []
    run_git_command(
        "update-ref", archive_ref_name(session_id, name), sha, *old, cwd=Path(project_path),
    )


def archive_branch(project_path: str | Path, session_id: str, ref: str, branch: str) -> None:
    found = run_git_command(
        "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", cwd=Path(project_path),
    )
    sha = found.stdout.strip()
    if found.returncode == 0 and sha:
        archive_sha(project_path, session_id, f"branch/{branch}", sha)


def drop_archive(project_path: str | Path, session_id: str) -> None:
    listed = run_git_command(
        "for-each-ref", "--format=%(refname)", f"{ARCHIVE_PREFIX}/{session_id}/",
        cwd=Path(project_path),
    )
    for ref in listed.stdout.split():
        run_git_command("update-ref", "-d", ref, cwd=Path(project_path))
