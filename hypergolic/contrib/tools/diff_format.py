"""Shared policy for presenting branch diffs to agents.

Always inline the diff body while excluding lock/generated files (which
stay visible in ``--stat``). When only excluded files changed, direct the
agent to fetch the diff with git if it wants to inspect them.
"""
from __future__ import annotations

#: Generated files excluded from inline diffs (still visible in the stat).
EXCLUDED_PATHSPECS = (
    ":(exclude)*.lock",
    ":(exclude)*-lock.json",
    ":(exclude)*-lock.yaml",
    ":(exclude)go.sum",
)

EXCLUDED_NOTE = (
    "Lock/generated files (`*.lock`, `*-lock.json`, `*-lock.yaml`, `go.sum`) "
    "are excluded here but visible in the stat above."
)


def fetch_diff_instruction(
    span: str, pre_command: str | None = None,
) -> str:
    """Tell the reading agent how to pull lockfile-only diffs itself."""
    command = f"git diff {span}"
    if pre_command:
        command = f"{pre_command} && {command}"
    return (
        "Only lock/generated files changed, which are not inlined. "
        f"Fetch the diff yourself: `{command}`, narrowed per file with `-- <path>`."
    )
