import asyncio
import os
import re
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from hypergolic.contrib.tools.host_resources._sh import mib, sh
from hypergolic.harness.primitives import InputSchema, Tool, ToolContext, ToolResult
from hypergolic.logging import BACKUP_COUNT, ERROR_LOG_PATH

_TS = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)")
_STALL = re.compile(r"Event loop stalled for (\d+)ms(?: in (.+))?")
_REPAIR = re.compile(r"Repairing broken message sequence: ([^\[]+?)(?: for .*?)?\s*\[session=(\w+)")


class ServerProcessInput(InputSchema):
    #: Log window for stall/repair counts.
    minutes: int = 60
    top_n: int = 5


def _scan_log(since: datetime) -> tuple[list[tuple[int, str]], Counter[str], Counter[str], Counter[str]]:
    stalls: list[tuple[int, str]] = []
    repair_sessions: Counter[str] = Counter()
    repair_kinds: Counter[str] = Counter()
    loggers: Counter[str] = Counter()
    # Rotated files first (oldest .N to .1), then the live file.
    paths = [ERROR_LOG_PATH.with_name(f"{ERROR_LOG_PATH.name}.{i}") for i in range(BACKUP_COUNT, 0, -1)]
    for path in [*paths, ERROR_LOG_PATH]:
        if path.exists():
            _scan_file(path, since, stalls, repair_sessions, repair_kinds, loggers)
    return stalls, repair_sessions, repair_kinds, loggers


def _scan_file(
    path: Path, since: datetime, stalls: list[tuple[int, str]],
    repair_sessions: Counter[str], repair_kinds: Counter[str], loggers: Counter[str],
) -> None:
    with path.open(errors="replace") as f:
        for line in f:
            m = _TS.match(line)
            if not m or datetime.fromisoformat(m.group(1)) < since:
                continue
            if (s := _STALL.search(line)):
                stalls.append((int(s.group(1)), (s.group(2) or "unknown").strip()))
            elif (r := _REPAIR.search(line)):
                repair_sessions[r.group(2)] += 1
                repair_kinds[r.group(1).strip()] += 1
            if (lg := re.search(r"\[(?:WARNING|ERROR|CRITICAL)\] ([\w.]+)", line)):
                loggers[lg.group(1)] += 1


async def run_server(inp: ServerProcessInput, ctx: ToolContext) -> ToolResult:
    pid = os.getpid()
    ps = (await sh("ps", "-p", str(pid), "-o", "pcpu=,rss=,etime=")).split()
    threads = (await sh("ps", "-M", "-p", str(pid))).count("\n") - 1
    out = [
        f"server pid {pid}: cpu {ps[0]}% (of one core), rss {mib(int(ps[1]))}, up {ps[2]}, threads {threads}"
        if len(ps) == 3 else f"server pid {pid}: ps failed: {' '.join(ps)}",
    ]

    kids = Counter()
    for line in (await sh("ps", "-Ao", "ppid=,command=")).splitlines():
        ppid, _, cmd = line.strip().partition(" ")
        if ppid == str(pid):
            parts = cmd.split()
            kids[Path(parts[0]).name + (f" {parts[1]}" if len(parts) > 1 else "")] += 1
    out.append(f"child processes: {sum(kids.values())}" + (
        " (" + ", ".join(f"{c} x{n}" for c, n in kids.most_common(inp.top_n)) + ")" if kids else ""))

    since = datetime.now() - timedelta(minutes=inp.minutes)
    stalls, rep_sess, rep_kinds, loggers = await asyncio.to_thread(_scan_log, since)
    out.append(f"\nerrors.log (+ rotated), last {inp.minutes}m:")
    if stalls:
        total = sum(ms for ms, _ in stalls)
        worst = sorted(stalls, reverse=True)[: inp.top_n]
        out.append(
            f"  loop stalls: {len(stalls)}, total {total / 1000:.1f}s "
            f"({total / (inp.minutes * 600):.2f}% of wall time), worst: "
            + ", ".join(f"{ms}ms in {where}" for ms, where in worst),
        )
        culprits = Counter(where for _, where in stalls)
        out.append("  stall culprits: " + ", ".join(f"{c} x{n}" for c, n in culprits.most_common(inp.top_n)))
    else:
        out.append("  loop stalls: 0")
    rep_total = sum(rep_sess.values())
    out.append(f"  message repairs: {rep_total}" + (
        f" in {len(rep_sess)} sessions; top: " + ", ".join(f"{s} x{n}" for s, n in rep_sess.most_common(inp.top_n))
        + "; kinds: " + ", ".join(f"{k} x{n}" for k, n in rep_kinds.most_common()) if rep_total else ""))
    out.append("  warnings by logger: " + (", ".join(f"{k} x{n}" for k, n in loggers.most_common(inp.top_n)) or "none"))
    return ToolResult.text("\n".join(out))


server_process_tool = Tool(
    id="hypergolic_server_process",
    name="Hypergolic Server Process",
    description=(
        "Read-only load profile of the running Hypergolic server: CPU, RSS, threads, "
        "child processes (e.g. in-flight docker exec), plus event-loop stalls (with culprits) "
        "and message-repair warnings per session from errors.log over a time window"
    ),
    input_schema=ServerProcessInput,
    run=run_server,
    approval="ALLOW",
    tags=["server", "process", "cpu", "memory", "threads", "event loop", "stall", "repair", "performance", "diagnose"],
)
