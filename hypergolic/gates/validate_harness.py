"""Gate that validates a merge candidate against the harness integrity + type checks."""

from __future__ import annotations

import asyncio
import io
import tarfile
import tempfile
import time
from pathlib import Path

import hypergolic.config.settings as settings
from hypergolic.gates.config import is_harness_project
from hypergolic.gates.request import GateVerdict, LandRequest, passed
from hypergolic.git.sandbox_repo import REPO_HARNESS
from hypergolic.harness.validate import validate_harness_dir

ARCHIVE_TIMEOUT_SECONDS = 30


async def _extract_candidate_tree(
    host_repo: Path,
    candidate: str,
    dest: Path,
    *,
    subpath: str = "",
) -> None:
    """Materialize *candidate* (or *subpath* within it) into *dest* without touching worktrees."""
    args = ["git", "archive", "--format=tar", candidate]
    if subpath:
        args.extend(["--", subpath])
    proc = await asyncio.create_subprocess_exec(
        *args,
        cwd=str(host_repo),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    async with asyncio.timeout(ARCHIVE_TIMEOUT_SECONDS):
        stdout, stderr = await proc.communicate()
    if proc.returncode != 0:
        err = stderr.decode(errors="replace").strip()
        if subpath and "did not match any files" in err:
            return
        raise RuntimeError(f"git archive failed: {err}")
    await asyncio.to_thread(_untar_bytes, stdout, dest)


def _untar_bytes(data: bytes, dest: Path) -> None:
    if not data:
        return
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tf:
        tf.extractall(dest, filter="data")


async def run_validate_harness(req: LandRequest) -> GateVerdict:
    started = time.monotonic()
    validating_harness_repo = (
        req.slot.repo == REPO_HARNESS or is_harness_project(req.project)
    )
    try:
        with tempfile.TemporaryDirectory(prefix="hg-validate-") as tmp:
            tmp_path = Path(tmp)
            if validating_harness_repo:
                await _extract_candidate_tree(req.slot.host_repo, req.candidate, tmp_path)
                issues, _ = await validate_harness_dir(tmp_path)
            else:
                subpath = req.project.extension_dir or ""
                await _extract_candidate_tree(
                    req.slot.host_repo, req.candidate, tmp_path, subpath=subpath,
                )
                issues, _ = await validate_harness_dir(
                    settings.HARNESS_DIR,
                    project_path=req.project.git_root,
                    workspace_path=str(tmp_path),
                )
    except Exception as exc:
        return GateVerdict(ok=False, lines=["✗ validate harness", f"  • {exc}"])

    if issues:
        return GateVerdict(
            ok=False,
            lines=["✗ validate harness", *(f"  • {i}" for i in issues)],
        )
    return GateVerdict(ok=True, lines=[passed("validate harness", started)])
