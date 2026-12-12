"""Tests for path resolution and read-approval logic.

Write approval is no longer gated in-process (files are edited via the sandbox
``cmd`` tool or the always-approved ``host_cmd`` tool), so the surviving
surface is ``resolve_path`` and the ``decide_read`` path used by dispatch.
"""

from pathlib import Path

import pytest

import hypergolic as hypergolic_pkg
from hypergolic.contrib.tools.approvals.constants import READONLY_ALLOWLIST
from hypergolic.contrib.tools.approvals.paths import (
    _is_within,
    _resolved_allowlist,
    in_project_or_readonly_allowlist,
)
from hypergolic.schemas import Session
from hypergolic.tools.paths import resolve_path
from tests._factories import build_session


def _session(scope: str = "/tmp/myproject") -> Session:
    """Session whose workspace (= working scope) is *scope*."""
    return build_session("sess-1", project_id="proj-1", project_path=scope, workspace_path=scope)


# ── constants ──────────────────────────


def test_readonly_allowlist_contains_installed_hg_source():
    """The allowlist must be a non-trivial list, and the installed hypergolic
    package directory must be on it."""
    assert isinstance(READONLY_ALLOWLIST, list) and len(READONLY_ALLOWLIST) >= 2
    hg_src = Path(hypergolic_pkg.__file__).resolve().parent
    resolved = [Path(p).expanduser().resolve() for p in READONLY_ALLOWLIST]
    assert hg_src in resolved


# ── resolve_path ────────────────────


def test_resolve_path_tilde():
    result = resolve_path("~/foo", _session("/tmp/proj"))
    assert result.is_absolute()
    assert "~" not in str(result)


# ── _resolved_allowlist ──────────────────


def test_resolved_allowlist_returns_absolute_paths():
    assert all(p.is_absolute() for p in _resolved_allowlist(_session()))


# ── _is_within ────────────────


@pytest.mark.parametrize(
    "path, parent, expected",
    [
        ("/a/b", "/a/b", True),       # same path
        ("/a/b/c", "/a/b", True),     # child
        ("/a/b", "/a/b/c", False),    # not a child
        ("/a/x", "/a/b", False),      # sibling
    ],
)
def test_is_within(path, parent, expected):
    assert _is_within(Path(path), Path(parent)) is expected


# ── in_project_or_readonly_allowlist ──────────────


@pytest.mark.parametrize(
    "path, expected, desc",
    [
        ("~/.aws/config", True, "aws config is allowlisted"),
        ("~/.aws/credentials", False, "aws credentials NOT allowlisted"),
        ("/etc/passwd", False, "random path"),
    ],
)
def test_in_project_or_allowlist_paths(path, expected, desc):
    session = _session("/tmp/other")
    assert in_project_or_readonly_allowlist(str(Path(path).expanduser()), session) is expected
