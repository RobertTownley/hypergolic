"""Tests for hypergolic.cli.init_cmd."""

from pathlib import Path
from unittest.mock import patch


import hypergolic.contrib as contrib_pkg
from hypergolic.cli.init_cmd import (
    init,
)


def test_init_targets_the_harness_dir_and_package_contrib():
    with patch("hypergolic.cli.init_cmd.init_impl") as mock_impl:
        init()
    kwargs = mock_impl.call_args.kwargs
    assert kwargs["contrib_dir"] == Path(contrib_pkg.__file__).parent
    assert [c.name for c in kwargs["shell_configs"]] == [".zshrc", ".bashrc"]


def test_main_template_uses_defaults():
    """The scaffolded main.py uses use_defaults() and no longer imports copied contrib."""
    template = (Path(contrib_pkg.__file__).parent / "main_template.py").read_text()
    assert "use_defaults()" in template
    assert "from contrib." not in template
