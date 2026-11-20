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
