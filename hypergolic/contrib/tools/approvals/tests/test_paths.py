"""Tests for hypergolic/contrib/tools/approvals/paths.py.

The only live consumer is ``decide_read`` (via the dispatch tool), so these
cover the read-approval surface, workspace scoping, and the hypergolic-source
readonly allowlist.
"""

from pathlib import Path
from unittest.mock import patch

import hypergolic as hypergolic_pkg
from hypergolic.contrib.tools.approvals.constants import READONLY_ALLOWLIST
from hypergolic.contrib.tools.approvals.paths import (
    _is_within,
)


def test_is_within_raises_type_error_returns_false():
    with patch.object(Path, "is_relative_to", side_effect=TypeError("bad type")):
        assert _is_within(Path("/a/b/c"), Path("/a")) is False


def test_is_within_raises_value_error_returns_false():
    with patch.object(Path, "is_relative_to", side_effect=ValueError("bad value")):
        assert _is_within(Path("/a/b/c"), Path("/a")) is False


def test_is_within_same_path_no_exception_needed():
    """Equal paths short-circuit before calling is_relative_to."""
    p = Path("/a/b")
    assert _is_within(p, p) is True


def test_hypergolic_package_dir_on_readonly_allowlist():
    """`from hypergolic import ...` resolves to the package dir; that dir
    must be on the readonly allowlist regardless of install mode."""

    pkg_dir = str(Path(hypergolic_pkg.__file__).resolve().parent)
    assert pkg_dir in READONLY_ALLOWLIST
