"""Tests for hypergolic/contrib/tools/approvals/paths.py.

The only live consumer is ``decide_read`` (via the dispatch tool), so these
cover the read-approval surface, worktree scoping, and the hypergolic-source
readonly allowlist.
"""

from pathlib import Path

import hypergolic as hypergolic_pkg
from hypergolic.contrib.tools.approvals.constants import READONLY_ALLOWLIST


def test_hypergolic_package_dir_on_readonly_allowlist():
    """`from hypergolic import ...` resolves to the package dir; that dir
    must be on the readonly allowlist regardless of install mode."""

    pkg_dir = str(Path(hypergolic_pkg.__file__).resolve().parent)
    assert pkg_dir in READONLY_ALLOWLIST
