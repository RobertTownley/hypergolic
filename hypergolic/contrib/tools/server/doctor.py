"""Diagnose the running Hypergolic server: process age, dev mode, code vs served-UI freshness."""
import asyncio
import os
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import hypergolic.api as api
from hypergolic.dev_mode import is_dev_mode, source_root
from hypergolic.harness.primitives import InputSchema, Tool, ToolContext, ToolResult


class ServerDoctorInput(InputSchema):
    ui_commits: int = 5


def _sh(*args: str, cwd: Path | None = None) -> str:
    return subprocess.run(args, capture_output=True, text=True, cwd=cwd and str(cwd)).stdout.strip()


def _etime_seconds(etime: str) -> int:
    days, _, rest = etime.rpartition("-")
    h, m, s = ([0, 0] + [int(p) for p in rest.split(":")])[-3:]
    return int(days or 0) * 86400 + h * 3600 + m * 60 + s


def _diagnose(inp: ServerDoctorInput) -> ToolResult:
    pid = os.getpid()
    up = _etime_seconds(_sh("ps", "-p", str(pid), "-o", "etime="))
    started = datetime.now() - timedelta(seconds=up)
    lines = [
        f"server pid {pid}, up {timedelta(seconds=up)} (started {started:%Y-%m-%d %H:%M})",
        f"dev mode: {is_dev_mode()} (HYPERGOLIC_DEV_MODE={os.environ.get('HYPERGOLIC_DEV_MODE', '<unset>')})",
        f"cwd: {os.getcwd()}",
    ]

    root = source_root()
    lines.append(f"source checkout: {root or 'none (installed package)'}")
    head_time = ui_time = None
    head = _sh("git", "log", "-1", "--format=%h %ct %s", cwd=root) if root else ""
    if head:
        sha, ct, subject = head.split(" ", 2)
        head_time = int(ct)
        ui_time = int(_sh("git", "log", "-1", "--format=%ct", "--", "ui/", cwd=root) or ct)
        dirty = _sh("git", "status", "--porcelain", cwd=root).splitlines()
        lines.append(
            f"HEAD: {sha} ({datetime.fromtimestamp(head_time):%Y-%m-%d %H:%M}) {subject}"
            + (f" [{len(dirty)} dirty paths]" if dirty else ""),
        )
        if inp.ui_commits:
            log = _sh("git", "log", f"-{inp.ui_commits}", "--format=%h %cr %s", "--", "ui/", cwd=root)
            lines.append("recent ui/ commits:\n  " + log.replace("\n", "\n  "))

    if head_time and started.timestamp() < head_time:
        lines.append("STALE: server process predates HEAD — in-memory python is old; restart.")

    dist = Path(api.__file__).resolve().parent / "ui_dist"
    assets = sorted((dist / "assets").glob("*")) if (dist / "assets").is_dir() else []
    if not assets:
        lines.append(f"ui bundle: MISSING ({dist})")
    else:
        built = max(p.stat().st_mtime for p in assets)
        names = ", ".join(p.name for p in assets if p.suffix in (".js", ".css"))
        lines.append(f"ui bundle: built {datetime.fromtimestamp(built):%Y-%m-%d %H:%M} ({names})")
        if ui_time:
            if built < ui_time:
                lines.append(
                    "STALE: bundle predates the last ui/ commit — the browser is running old UI. "
                    "Restart the server (dev mode rebuilds) or `cd ui && pnpm build`, then reload the tab.",
                )
            else:
                lines.append("OK: bundle is newer than the last ui/ commit")
    return ToolResult.text("\n".join(lines))


async def run_server_doctor(inp: ServerDoctorInput, ctx: ToolContext) -> ToolResult:
    return await asyncio.to_thread(_diagnose, inp)


server_doctor_tool = Tool(
    id="server_doctor",
    name="Server Doctor",
    description=(
        "Introspect the running Hypergolic server on the host: pid/uptime, dev mode, "
        "source checkout HEAD vs served ui_dist build time, recent ui/ commits. "
        "Answers 'is the browser running the code that landed?' and 'does the server need a restart?'"
    ),
    input_schema=ServerDoctorInput,
    run=run_server_doctor,
    approval="ALLOW",
    tags=["server", "process", "uptime", "stale", "bundle", "ui_dist", "dev mode", "restart", "diagnose", "version"],
)
