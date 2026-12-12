"""Session workspace naming helpers.

Workspaces live at ``<workspaces_root>/<project_id>/<sanitized_branch>/`` on
branch ``<base_branch>-<session_id>``. The dir is a plain bind-mount target:
the repo itself is cloned *inside* the session's sandbox (see
docs/sandbox-lifecycle.md), so nothing here touches git.
"""

from __future__ import annotations

from pathlib import Path

from hypergolic.config.settings import workspaces_root

_UNSAFE_PATH_CHARS = str.maketrans({
    "/": "-",
    "\\": "-",
    ":": "-",
    "*": "-",
    "?": "-",
    '"': "-",
    "<": "-",
    ">": "-",
    "|": "-",
    " ": "-",
})


def sanitize_branch_for_path(branch: str) -> str:
    """Replace path-hostile characters (slashes etc.) with ``-``."""
    return branch.translate(_UNSAFE_PATH_CHARS)


def workspace_branch_name(session_id: str, base_branch: str) -> str:
    """``<base_branch>-<session_id>``; composes naturally for subagents."""
    return f"{base_branch}-{session_id}"


def workspace_path_for(project_id: str, branch: str) -> Path:
    return workspaces_root() / project_id / sanitize_branch_for_path(branch)
