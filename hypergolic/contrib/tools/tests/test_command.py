"""Tests for contrib/tools/command.py — run_host_command."""

import subprocess
from unittest.mock import AsyncMock, patch

import pytest
from pydantic import ValidationError

from hypergolic.contrib.tools.command import (
    CommandInput,
    command_tool,
    run_host_command,
)
from hypergolic.harness.primitives.tool import ToolContext
from tests._factories import approval_of, build_session


@pytest.fixture
def ctx(broadcast) -> ToolContext:
    # project_path="/tmp/p" is the session's default working_directory().
    return ToolContext(session=build_session(project_path="/tmp/p"), broadcast=broadcast, tool_id="command")


def _completed(returncode: int = 0, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess([], returncode, stdout=stdout, stderr=stderr)


def _patch_subprocess(**kwargs):
    return patch("hypergolic.contrib.tools.command.run_subprocess", new=AsyncMock(**kwargs))


# ── Tool metadata ─────────────────────────────────────────────────────────────


def test_command_tool_metadata():
    assert command_tool.id == "host_cmd"
    assert command_tool.run is run_host_command
    # Shell commands can't be statically checked — always require approval.
    assert approval_of(command_tool) == "REQUIRE_APPROVAL"


# ── Success cases ─────────────────────────────────────────────────────────────


async def test_host_command_passes_streams_and_exit_code_through(ctx):
    with _patch_subprocess(return_value=_completed(returncode=3, stdout="a\n", stderr="b\n")):
        result = await run_host_command(CommandInput(command="x"), ctx)
    assert (result.stdout, result.stderr, result.exit_code) == ("a\n", "b\n", 3)


async def test_host_command_empty_output_stays_empty(ctx):
    with _patch_subprocess(return_value=_completed(returncode=0)):
        result = await run_host_command(CommandInput(command="true"), ctx)
    assert (result.stdout, result.stderr, result.exit_code) == ("", "", 0)
    assert not result.is_error


async def test_host_command_rejects_empty_command():
    with pytest.raises(ValidationError):
        CommandInput(command="")


# ── Failure cases ─────────────────────────────────────────────────────────────


async def test_host_command_nonzero_exit_code(ctx):
    with _patch_subprocess(return_value=_completed(returncode=1, stderr="error message")):
        result = await run_host_command(CommandInput(command="false"), ctx)
    assert result.is_error
    assert result.exit_code == 1
    assert result.stderr == "error message"


async def test_host_command_timeout_exits_124(ctx):
    with _patch_subprocess(side_effect=subprocess.TimeoutExpired("sleep", 1)):
        result = await run_host_command(CommandInput(command="sleep 100"), ctx)
    assert result.is_error
    assert result.exit_code == 124
    assert "timed out" in result.stderr and "60 seconds" in result.stderr


async def test_host_command_file_not_found(ctx):
    with _patch_subprocess(side_effect=FileNotFoundError()):
        result = await run_host_command(CommandInput(command="ls", working_directory="/nonexistent/path"), ctx)
    assert result.is_error
    assert result.exit_code == 126
    assert "/nonexistent/path" in result.stderr


async def test_host_command_generic_exception(ctx):
    with _patch_subprocess(side_effect=RuntimeError("unexpected failure")):
        result = await run_host_command(CommandInput(command="something"), ctx)
    assert result.is_error
    assert result.exit_code == 125
    assert "unexpected failure" in result.stderr


# ── Working directory ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("working_directory, expected_cwd", [
    (None, "/tmp/hg-test-wt/s-1"),  # falls back to session.working_directory()
    ("/custom/dir", "/custom/dir"),  # explicit override
])
async def test_host_command_working_directory(ctx, working_directory, expected_cwd):
    captured: dict[str, object] = {}

    async def mock_run_subprocess(*args, **kwargs):
        captured.update(kwargs)
        return _completed(returncode=0)

    inp = CommandInput(command="pwd", working_directory=working_directory)
    with patch("hypergolic.contrib.tools.command.run_subprocess", new=mock_run_subprocess):
        await run_host_command(inp, ctx)
    assert captured["cwd"] == expected_cwd


# ── Timeout / env defaults ────────────────────────────────────────────────────


async def test_host_command_honors_timeout(ctx):
    captured: dict[str, object] = {}

    async def mock_run_subprocess(*args, **kwargs):
        captured.update(kwargs)
        return _completed(returncode=0)

    with patch("hypergolic.contrib.tools.command.run_subprocess", new=mock_run_subprocess):
        await run_host_command(CommandInput(command="sleep 1", timeout=300), ctx)

    assert captured["timeout"] == 300


async def test_host_command_uses_default_timeout_and_inherits_env(ctx):
    captured: dict[str, object] = {}

    async def mock_run_subprocess(*args, **kwargs):
        captured.update(kwargs)
        return _completed(returncode=0)

    with patch("hypergolic.contrib.tools.command.run_subprocess", new=mock_run_subprocess):
        await run_host_command(CommandInput(command="env"), ctx)

    assert captured["timeout"] == 60
    assert "env" not in captured  # subprocess inherits the parent environment
