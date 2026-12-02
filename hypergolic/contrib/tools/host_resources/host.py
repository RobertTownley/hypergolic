import os
import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Literal

from hypergolic.contrib.tools.host_resources._sh import mib, sh
from hypergolic.harness.primitives import InputSchema, Tool, ToolContext, ToolResult

# (group, regex on the full command path). First match wins.
_GROUPS = [
    ("orbstack-vm", r"Virtualization\.VirtualMachine|OrbStack Helper|/orbstack|vmgr"),
    ("docker-cli", r"(^|/)docker( |$)|com\.docker"),
    ("hypergolic", r"hypergolic|uvicorn"),
    ("browser", r"Chrome|Safari|WebKit|Firefox|Arc\.app"),
    ("editor", r"Code Helper|Visual Studio Code|Cursor|PyCharm"),
]


@dataclass
class _Group:
    cpu: float = 0.0
    rss: int = 0
    procs: int = 0


class HostProcessesInput(InputSchema):
    top_n: int = 15
    sort: Literal["cpu", "mem"] = "cpu"


def _group(cmd: str) -> str:
    return next((g for g, rx in _GROUPS if re.search(rx, cmd)), "other")


async def _summary() -> list[str]:
    raw = await sh("sysctl", "-n", "hw.ncpu", "hw.memsize", "vm.loadavg", "vm.swapusage")
    lines = raw.splitlines()
    if len(lines) < 4:
        return [f"sysctl: {raw.strip()}"]
    ncpu, memsize = int(lines[0]), int(lines[1])
    pressure = await sh("memory_pressure", "-Q")
    free = re.search(r"free percentage: (\d+%)", pressure)
    return [
        f"cpus {ncpu}, ram {memsize / 2**30:.0f}GiB, load {lines[2].strip('{} ')} (1/5/15m; >{ncpu} = saturated)",
        f"swap {lines[3].strip()}",
        f"memory free: {free.group(1) if free else pressure.strip()[:120]}",
    ]


async def run_host(inp: HostProcessesInput, ctx: ToolContext) -> ToolResult:
    out = await _summary()
    # pcpu: % of one core (decaying avg); rss KiB. `command` last: may hold spaces.
    raw = await sh("ps", "-Ao", "pid=,ppid=,pcpu=,rss=,etime=,command=")
    if raw.startswith("(error"):
        return ToolResult.text("\n".join([*out, raw]), is_error=True)
    rows = []
    for line in raw.splitlines():
        parts = line.split(None, 5)
        if len(parts) == 6:
            pid, _ppid, cpu, rss, etime, cmd = parts
            rows.append((int(pid), float(cpu), int(rss), etime, cmd))

    groups: dict[str, _Group] = defaultdict(_Group)
    for _, cpu, rss, _, cmd in rows:
        g = groups[_group(cmd)]
        g.cpu += cpu
        g.rss += rss
        g.procs += 1
    total_cpu = sum(g.cpu for g in groups.values())
    out.append(f"\nby group (cpu = % of one core; total {total_cpu:.0f}%):")
    for name, g in sorted(groups.items(), key=lambda kv: -kv[1].cpu):
        out.append(f"  {name:<12} cpu {g.cpu:6.1f}%  rss {mib(g.rss):>10}  procs {g.procs}")

    key = (lambda r: -r[1]) if inp.sort == "cpu" else (lambda r: -r[2])
    me = os.getpid()
    out.append(f"\ntop {inp.top_n} by {inp.sort}:  pid  cpu%  rss  elapsed  group  command")
    for pid, cpu, rss, etime, cmd in sorted(rows, key=key)[: inp.top_n]:
        tag = "hypergolic-server" if pid == me else _group(cmd)
        out.append(f"  {pid:>6} {cpu:5.1f} {mib(rss):>9} {etime:>11}  {tag:<12} {cmd[:110]}")
    return ToolResult.text("\n".join(out))


host_processes_tool = Tool(
    id="host_processes",
    name="Host Processes",
    description=(
        "Read-only macOS host snapshot: CPU count, load average, memory free %, swap, "
        "process CPU/RSS grouped (orbstack-vm, docker-cli, hypergolic, browser, ...) and top N. "
        "First step when the host is hot, the fan runs, or the machine is slow"
    ),
    input_schema=HostProcessesInput,
    run=run_host,
    approval="ALLOW",
    tags=["host", "cpu", "memory", "ram", "swap", "load", "fan", "slow", "ps", "top", "orbstack", "diagnose", "performance"],
)
