"""Per-turn git diff capture across the sandbox's ``/app`` and ``/harness`` repos.

Snapshots each repo's working tree into a temporary ``GIT_INDEX_FILE`` via
``git write-tree`` (never mutating the real index) before and after a turn's
tool calls, then diffs only what that turn changed. All failures fail open so
UI metadata collection never interferes with tool execution.
"""

import logging
import shlex
from dataclasses import dataclass
from typing import Any

from hypergolic.db.models import DBSandbox
from hypergolic.sandbox.manager import sandbox_rows
from hypergolic.sandbox.manager.exec import exec_in_sandbox
from hypergolic.sandbox.model.constants import (
    HARNESS_MOUNT,
    SANDBOX_TOOL_ID,
    WORKSPACE_MOUNT,
)

logger = logging.getLogger(__name__)

SANDBOX_REPOS: tuple[tuple[str, str], ...] = (
    ("app", WORKSPACE_MOUNT),
    ("harness", HARNESS_MOUNT),
)

EMPTY_TREE_SHA = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
MAX_DIFF_BYTES = 24_576
GIT_DELTA_TIMEOUT_S = 10

_MARKER_REPO = "===HG_DELTA_REPO:"
_MARKER_NUMSTAT = "===HG_DELTA_NUMSTAT==="
_MARKER_STATUS = "===HG_DELTA_STATUS==="
_MARKER_COMMITS = "===HG_DELTA_COMMITS==="
_MARKER_DIFF = "===HG_DELTA_DIFF==="

_SNAP_HELPER = r"""
_hg_snap() {
  local name="$1" dir="$2"
  git -C "$dir" rev-parse --is-inside-work-tree >/dev/null 2>&1 || return 0
  local head dirty idx tmp tree
  head=$(git -C "$dir" rev-parse --verify -q HEAD 2>/dev/null || true)
  if dirty=$(git -C "$dir" status --porcelain -unormal 2>/dev/null) && [ -z "$dirty" ]; then
    if [ -n "$head" ]; then
      tree=$(git -C "$dir" rev-parse --verify -q "$head^{tree}" 2>/dev/null || true)
    else
      tree="__EMPTY_TREE__"
    fi
    printf '%s\t%s\t%s\n' "$name" "$head" "$tree"
    return 0
  fi
  tmp=$(mktemp)
  idx=$(git -C "$dir" rev-parse --git-path index 2>/dev/null || true)
  if [ -n "$idx" ] && (cd "$dir" && [ -f "$idx" ]); then
    (cd "$dir" && cp "$idx" "$tmp")
  else
    rm -f "$tmp"
  fi
  GIT_INDEX_FILE="$tmp" git -C "$dir" add -A >/dev/null 2>&1 || true
  tree=$(GIT_INDEX_FILE="$tmp" git -C "$dir" write-tree 2>/dev/null || true)
  rm -f "$tmp"
  printf '%s\t%s\t%s\n' "$name" "$head" "$tree"
}
""".replace("__EMPTY_TREE__", EMPTY_TREE_SHA)

@dataclass(frozen=True)
class RepoSnapshot:
    head: str
    tree: str


def build_snapshot_script(repos: tuple[tuple[str, str], ...] = SANDBOX_REPOS) -> str:
    lines = [_SNAP_HELPER.strip()]
    for name, path in repos:
        lines.append(f"_hg_snap {shlex.quote(name)} {shlex.quote(path)}")
    return "\n".join(lines)


def parse_snapshot_output(stdout: str) -> dict[str, RepoSnapshot]:
    snapshots: dict[str, RepoSnapshot] = {}
    for line in stdout.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        name, head, tree = parts
        if name and (head or tree):
            snapshots[name] = RepoSnapshot(head=head, tree=tree)
    return snapshots


def build_diff_script(
    before: dict[str, RepoSnapshot] | None,
    repos: tuple[tuple[str, str], ...] = SANDBOX_REPOS,
) -> str:
    cap = MAX_DIFF_BYTES + 1
    helper = f"""{_SNAP_HELPER.strip()}
_hg_diff() {{
  local name="$1" dir="$2" base_head="$3" base_tree="$4"
  local snap after_head after_tree
  snap=$(_hg_snap "$name" "$dir")
  [ -n "$snap" ] || return 0
  IFS=$'\\t' read -r _ after_head after_tree <<< "$snap"
  if [ -z "$base_tree" ]; then
    base_tree="${{after_head:-{EMPTY_TREE_SHA}}}"
  fi
  local has_tree_diff=0 has_commits=0
  if [ -n "$after_tree" ] && [ "$base_tree" != "$after_tree" ]; then
    has_tree_diff=1
  fi
  if [ -n "$base_head" ] && [ -n "$after_head" ] && [ "$base_head" != "$after_head" ]; then
    has_commits=1
  fi
  if [ "$has_tree_diff" -eq 0 ] && [ "$has_commits" -eq 0 ]; then
    return 0
  fi
  printf '%s%s===\\n' {shlex.quote(_MARKER_REPO)} "$name"
  if [ "$has_tree_diff" -eq 1 ]; then
    printf '%s\\n' {shlex.quote(_MARKER_NUMSTAT)}
    git -C "$dir" diff --numstat --no-renames "$base_tree" "$after_tree" 2>/dev/null || true
    printf '%s\\n' {shlex.quote(_MARKER_STATUS)}
    git -C "$dir" diff --name-status --no-renames "$base_tree" "$after_tree" 2>/dev/null || true
  fi
  if [ "$has_commits" -eq 1 ]; then
    printf '%s\\n' {shlex.quote(_MARKER_COMMITS)}
    git -C "$dir" log --format='%h%x09%s' "$base_head..$after_head" 2>/dev/null || true
  fi
  if [ "$has_tree_diff" -eq 1 ]; then
    printf '%s\\n' {shlex.quote(_MARKER_DIFF)}
    git -C "$dir" diff --no-color --no-ext-diff --no-renames -U3 "$base_tree" "$after_tree" 2>/dev/null | head -c {cap} || true
    printf '\\n'
  fi
}}"""
    lines = [helper]
    for name, path in repos:
        prev = before.get(name) if before else None
        base_head = prev.head if prev else ""
        base_tree = prev.tree if prev else ""
        lines.append(
            f"_hg_diff {shlex.quote(name)} {shlex.quote(path)} "
            f"{shlex.quote(base_head)} {shlex.quote(base_tree)}"
        )
    return "\n".join(lines)


def _parse_repo_section(name: str, body: str) -> dict[str, Any] | None:
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in body.splitlines():
        if line in (_MARKER_NUMSTAT, _MARKER_STATUS, _MARKER_COMMITS, _MARKER_DIFF):
            current = line
            sections[current] = []
        elif current is not None:
            sections[current].append(line)

    statuses: dict[str, str] = {}
    for line in sections.get(_MARKER_STATUS, ()):
        parts = line.split("\t", 1)
        if len(parts) == 2 and parts[1]:
            statuses[parts[1]] = parts[0][:1]

    files: list[dict[str, Any]] = []
    for line in sections.get(_MARKER_NUMSTAT, ()):
        parts = line.split("\t", 2)
        if len(parts) != 3 or not parts[2]:
            continue
        add_s, del_s, path = parts
        binary = add_s == "-" or del_s == "-"
        files.append({
            "path": path,
            "status": statuses.get(path, "M"),
            "added": 0 if binary else int(add_s),
            "deleted": 0 if binary else int(del_s),
            **({"binary": True} if binary else {}),
        })

    commits: list[dict[str, str]] = []
    for line in sections.get(_MARKER_COMMITS, ()):
        parts = line.split("\t", 1)
        if len(parts) == 2 and parts[0]:
            commits.append({"sha": parts[0], "subject": parts[1]})

    if not files and not commits:
        return None

    raw_diff = "\n".join(sections.get(_MARKER_DIFF, ())).rstrip("\n")
    truncated = len(raw_diff.encode("utf-8", errors="ignore")) > MAX_DIFF_BYTES
    if truncated:
        raw_diff = raw_diff[:MAX_DIFF_BYTES]

    entry: dict[str, Any] = {"repo": name, "files": files}
    if commits:
        entry["commits"] = commits
    if raw_diff:
        entry["diff"] = raw_diff
        if truncated:
            entry["diff_truncated"] = True
    return entry


def parse_diff_output(stdout: str) -> dict[str, Any] | None:
    repos: list[dict[str, Any]] = []
    chunks = stdout.split(_MARKER_REPO)
    for chunk in chunks[1:]:
        end = chunk.find("===\n")
        if end == -1:
            continue
        name = chunk[:end]
        body = chunk[end + 4 :]
        parsed = _parse_repo_section(name, body)
        if parsed is not None:
            repos.append(parsed)
    return {"repos": repos} if repos else None


async def _running_sandbox(session_id: str) -> DBSandbox | None:
    sandbox = await sandbox_rows.get(session_id, SANDBOX_TOOL_ID)
    if sandbox is None or sandbox.status != "running":
        return None
    return sandbox


async def snapshot_sandbox_repos(session_id: str) -> dict[str, RepoSnapshot] | None:
    """Capture ``/app`` and ``/harness`` tree/HEAD SHAs before a turn runs."""
    try:
        sandbox = await _running_sandbox(session_id)
        if sandbox is None:
            return None
        res = await exec_in_sandbox(
            session_id=session_id,
            tool_id=SANDBOX_TOOL_ID,
            command=build_snapshot_script(),
            timeout=GIT_DELTA_TIMEOUT_S,
            sandbox_id=SANDBOX_TOOL_ID,
            persist_state=False,
            restore_cwd=False,
            measure_cpu=False,
            sandbox=sandbox,
        )
        if res.returncode != 0:
            return None
        return parse_snapshot_output(res.stdout)
    except Exception:
        logger.debug("sandbox git snapshot failed for session %s", session_id, exc_info=True)
        return None


async def diff_sandbox_repos(
    session_id: str,
    before: dict[str, RepoSnapshot] | None,
) -> dict[str, Any] | None:
    """Return per-repo file/commit deltas produced during a turn, or ``None``."""
    try:
        sandbox = await _running_sandbox(session_id)
        if sandbox is None:
            return None
        res = await exec_in_sandbox(
            session_id=session_id,
            tool_id=SANDBOX_TOOL_ID,
            command=build_diff_script(before),
            timeout=GIT_DELTA_TIMEOUT_S,
            sandbox_id=SANDBOX_TOOL_ID,
            persist_state=False,
            restore_cwd=False,
            measure_cpu=False,
            sandbox=sandbox,
        )
        if res.returncode != 0:
            return None
        return parse_diff_output(res.stdout)
    except Exception:
        logger.debug("sandbox git diff failed for session %s", session_id, exc_info=True)
        return None
