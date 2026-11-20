from __future__ import annotations

import atexit
import shutil
import subprocess
import tempfile
from pathlib import Path

class FakeGit:
    def __init__(self, responses: dict[tuple[str, ...], str] | None = None) -> None:
        self.responses = dict(responses or {})
        self.calls: list[tuple[str, ...]] = []

    async def __call__(self, cwd: Path, *args: str, **_: object) -> str:
        self.calls.append(args)
        matches = [p for p in self.responses if args[:len(p)] == p]
        return self.responses[max(matches, key=len)] if matches else ""

    async def run(self, *args: str, cwd: Path | None = None, **_: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(["git", *args], 0, await self(cwd or Path(), *args), "")


def run_git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True, capture_output=True, text=True,
    )


_template: Path | None = None


def init_repo(path: Path) -> None:
    global _template
    if path.exists() and any(path.iterdir()):
        _init_in_place(path)
        return
    if _template is None:
        _template = Path(tempfile.mkdtemp(prefix="hg-git-template-")) / "repo"
        _init_in_place(_template)
        atexit.register(shutil.rmtree, _template.parent, True)
    shutil.copytree(_template, path, symlinks=True, dirs_exist_ok=True)


def _init_in_place(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "main", str(path)], check=True, capture_output=True)
    run_git(path, "config", "user.email", "t@t")
    run_git(path, "config", "user.name", "t")
    (path / "README.md").write_text("readme\n")
    run_git(path, "add", "-A")
    run_git(path, "commit", "-m", "init")
