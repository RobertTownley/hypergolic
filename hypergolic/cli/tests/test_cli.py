"""Tests for hypergolic CLI modules: app, doctor_cmd, setup, update_cmd, version."""

from unittest.mock import patch

import click
import pytest
import typer
from typer.testing import CliRunner

from hypergolic.cli.app import _version_callback, app
from hypergolic.cli.setup import (
    build_ui,
    run_migrations,
)
from hypergolic.cli.version import get_version


# version.py
def test_get_version_returns_string():
    v = get_version()
    assert isinstance(v, str)
    assert len(v) > 0


def test_get_version_returns_unknown_on_exception():
    with patch("hypergolic.cli.version.pkg_version", side_effect=Exception("not found")):
        v = get_version()
    assert v == "unknown"
# app.py — CLI entry point
@pytest.mark.parametrize("flag", ["--version", "-v"])
def test_app_version_flag(flag):
    result = CliRunner().invoke(app, [flag])
    assert result.exit_code == 0
    assert "hypergolic" in result.output


def test_version_callback():
    _version_callback(False)  # no Exit raised
    with pytest.raises(typer.Exit):
        _version_callback(True)


def test_app_registers_commands():
    result = CliRunner().invoke(app, ["--help"])
    for cmd in ("init", "update", "doctor"):
        assert cmd in result.output
# doctor_cmd.py


# setup.py
def test_setup_run_migrations():
    """run_migrations calls alembic upgrade head."""
    with patch("hypergolic.cli.setup.alembic_command.upgrade") as mock_upgrade:
        run_migrations()

    mock_upgrade.assert_called_once()
    assert mock_upgrade.call_args[0][1] == "head"
    # fileConfig in env.py would replace the harness's root handlers.
    assert mock_upgrade.call_args[0][0].attributes["configure_logger"] is False


def test_setup_build_ui_no_source():
    """build_ui raises Exit(1) when no UI source found."""
    with (
        patch("hypergolic.cli.setup._find_ui_source_dir", return_value=None),
        pytest.raises((SystemExit, typer.Exit, click.exceptions.Exit)),
    ):
        build_ui()


# update_cmd.py
