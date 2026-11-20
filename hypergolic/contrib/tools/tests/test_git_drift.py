"""Host-branch vs GitHub drift notes, against real repos."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from hypergolic.contrib.tools.git_drift import base_behind_note, drift_note
from tests.helpers.git import commit_file

pytestmark = pytest.mark.timeout(15)


@pytest.fixture
def host(repo, tmp_path) -> Path:
    """`repo` plays GitHub; `host` is the user's clone of it."""
    host = tmp_path / "host"
    subprocess.run(["git", "clone", "--quiet", str(repo), str(host)], check=True, capture_output=True)
    return host


def _fetch(host: Path) -> None:
    subprocess.run(["git", "fetch", "--quiet", "origin"], cwd=host, check=True)


async def test_in_step_or_missing_says_nothing(host):
    assert await drift_note(host, "main") == ""
    assert await drift_note(host, "nope") == ""


async def test_behind_points_at_upstream_and_git_sync(repo, host):
    commit_file(repo, "a.txt", "a\n", "upstream work")
    _fetch(host)
    note = await drift_note(host, "main")
    assert "behind GitHub's by 1" in note and "upstream/main" in note and "git_sync" in note


async def test_diverged_and_ahead(repo, host):
    commit_file(host, "b.txt", "b\n", "local work")
    assert "1 ahead" in await drift_note(host, "main")
    commit_file(repo, "a.txt", "a\n", "upstream work")
    _fetch(host)
    assert "diverged" in await drift_note(host, "main")


async def test_base_behind_note_fetches_github_base_itself(repo, host):
    assert await base_behind_note(host, "main", "main") == ""
    commit_file(repo, "a.txt", "a\n", "upstream work")
    note = await base_behind_note(host, "main", "main")
    assert "behind GitHub's `main` by 1" in note and "git merge upstream/main" in note
