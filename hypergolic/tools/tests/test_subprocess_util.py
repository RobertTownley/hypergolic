"""Tests for hypergolic.tools.subprocess_util."""

import subprocess
import sys
from unittest.mock import MagicMock, patch

from hypergolic.tools.subprocess_util import (
    _build_env,
    _strip_own_virtual_env,
    run_subprocess,
)


def test_build_env_uses_os_environ_when_no_existing_env():
    """When existing_env is None but env_overrides is provided, os.environ is used as base."""
    result = _build_env(
        env_file=None,
        env_overrides={"TEST_OVERRIDE": "test_val"},
        cwd=None,
        existing_env=None,
    )
    assert result is not None
    assert result["TEST_OVERRIDE"] == "test_val"


async def test_run_subprocess_defaults_capture_output_and_text():
    """run_subprocess sets capture_output=True and text=True by default."""
    fake_result = MagicMock(spec=subprocess.CompletedProcess)

    with patch("subprocess.run", return_value=fake_result) as mock_run:
        result = await run_subprocess(["echo", "hello"])

    mock_run.assert_called_once()
    call_kwargs = mock_run.call_args[1]
    assert call_kwargs["capture_output"] is True
    assert call_kwargs["text"] is True
    assert result is fake_result


async def test_run_subprocess_with_env_overrides():
    """env_overrides are built into kwargs[env] before calling subprocess.run."""
    fake_result = MagicMock(spec=subprocess.CompletedProcess)

    with patch("subprocess.run", return_value=fake_result) as mock_run:
        await run_subprocess(
            ["env"],
            env_overrides={"MY_VAR": "my_value"},
        )

    call_kwargs = mock_run.call_args[1]
    assert "env" in call_kwargs
    assert call_kwargs["env"]["MY_VAR"] == "my_value"


def test_strip_own_virtual_env_removes_when_matches_sys_prefix():
    env = {"VIRTUAL_ENV": sys.prefix, "OTHER": "keep"}
    result = _strip_own_virtual_env(env)
    assert "VIRTUAL_ENV" not in result
    assert result["OTHER"] == "keep"


def test_strip_own_virtual_env_preserves_foreign_value():
    env = {"VIRTUAL_ENV": "/some/other/venv", "OTHER": "keep"}
    result = _strip_own_virtual_env(env)
    assert result["VIRTUAL_ENV"] == "/some/other/venv"


def test_strip_own_virtual_env_no_op_when_unset():
    env = {"OTHER": "keep"}
    result = _strip_own_virtual_env(env)
    assert result == {"OTHER": "keep"}


async def test_run_subprocess_strips_own_virtual_env_when_inheriting(monkeypatch):
    """Implicit env inheritance drops our own VIRTUAL_ENV so child `uv run` doesn't warn."""
    monkeypatch.setenv("VIRTUAL_ENV", sys.prefix)
    fake_result = MagicMock(spec=subprocess.CompletedProcess)

    with patch("subprocess.run", return_value=fake_result) as mock_run:
        await run_subprocess(["echo"])

    call_kwargs = mock_run.call_args[1]
    assert "env" in call_kwargs
    assert "VIRTUAL_ENV" not in call_kwargs["env"]


async def test_run_subprocess_preserves_foreign_virtual_env(monkeypatch):
    """A deliberately different VIRTUAL_ENV set in the environment is passed through."""
    monkeypatch.setenv("VIRTUAL_ENV", "/deliberately/different/venv")
    fake_result = MagicMock(spec=subprocess.CompletedProcess)

    with patch("subprocess.run", return_value=fake_result) as mock_run:
        await run_subprocess(["echo"])

    call_kwargs = mock_run.call_args[1]
    assert call_kwargs["env"]["VIRTUAL_ENV"] == "/deliberately/different/venv"
