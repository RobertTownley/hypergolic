from __future__ import annotations

import subprocess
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

