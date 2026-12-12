import subprocess
from pathlib import Path
from unittest.mock import patch

from hypergolic.git.commands import (
    GitCommandError,
    git_repo_root,
    run_git_command,
)


def test_git_command_error_attrs():
    err = GitCommandError(command="push", returncode=128, stderr="fatal", stdout="out")
    assert err.command == "push"
    assert err.returncode == 128
    assert err.stderr == "fatal"
    assert err.stdout == "out"
    assert "push" in str(err)
    assert "128" in str(err)


def test_git_command_error_default_stdout():
    err = GitCommandError("pull", 1, "err")
    assert err.stdout == ""


def test_git_repo_root_success():
    with patch("hypergolic.git.commands.subprocess.run") as mock:
        mock.return_value = subprocess.CompletedProcess([], 0, stdout="/repo\n")
        assert git_repo_root() == Path("/repo")


def test_git_repo_root_fallback_on_error():
    with patch("hypergolic.git.commands.subprocess.run", side_effect=FileNotFoundError):
        assert git_repo_root() == Path.cwd()


def test_git_repo_root_fallback_on_bad_exit():
    with patch(
        "hypergolic.git.commands.subprocess.run",
        side_effect=subprocess.CalledProcessError(128, "git"),
    ):
        assert git_repo_root() == Path.cwd()


def test_run_git_command_default_cwd():
    with (
        patch("hypergolic.git.commands.git_repo_root", return_value=Path("/r")),
        patch("hypergolic.git.commands.subprocess.run") as mock,
    ):
        mock.return_value = subprocess.CompletedProcess([], 0, stdout="", stderr="")
        run_git_command("log")
    assert mock.call_args[1]["cwd"] == Path("/r")


async def test_aroute_for_sandbox_and_aargv(tmp_path):
    from unittest.mock import AsyncMock

    from hypergolic.db.models import DBSandbox
    from hypergolic.git import container_git
    from tests.conftest import make_session

    workspace = tmp_path / "ws"
    workspace.mkdir()
    sid = make_session(project_id="proj-1", workspace_path=str(workspace))

    routed, route = await container_git.aroute_for_sandbox(workspace)
    assert routed is True
    assert route == ("/app", sid, "proj-1")
    assert await container_git.aroutes_to_sandbox(workspace) is True

    fake_sandbox = DBSandbox(
        session_id=sid,
        tool_id="cmd",
        status="running",
        compose_project="hg-s1-cmd",
        config_path="/tmp/c.yml",
    )
    with (
        patch.object(container_git, "_arunning_sandbox_row", AsyncMock(return_value=fake_sandbox)),
        patch.object(container_git, "_container_for_sandbox", return_value="hg-s1-cmd-dev-1"),
    ):
        argv = await container_git._aargv(workspace, ("status",), route=route)
    assert argv == ["docker", "exec", "-i", "hg-s1-cmd-dev-1", "git", "-C", "/app", "status"]
