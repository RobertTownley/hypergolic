import json
import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from hypergolic.db.engine import run_db
from hypergolic.db.models import DBSandbox, DBSession
from hypergolic.harness.primitives import InputSchema, Tool, ToolContext, ToolResult
from hypergolic.sandbox.manager.provisioning import COMPOSE_PROJECT_PREFIX

from hypergolic.contrib.tools.host_resources._sh import sh

_UNITS = {"b": 1 / 2**20, "kib": 1 / 1024, "kb": 1 / 1024, "mib": 1, "mb": 1, "gib": 1024, "gb": 1024}
_NO_PROJECT = "(no compose project)"
_SessionMap = dict[str, tuple[str, str, datetime]]


class HostDockerInput(InputSchema):
    #: Also list each container, not only the per-sandbox totals.
    containers: bool = False
    #: Filter to compose projects or session ids containing this text.
    match: str | None = None


@dataclass
class _Container:
    name: str
    cpu: float
    mem: float
    pids: int
    status: str


@dataclass
class _Project:
    cpu: float = 0.0
    mem: float = 0.0
    pids: int = 0
    containers: list[_Container] = field(default_factory=list)


@dataclass
class _StateTotal:
    projects: int = 0
    cpu: float = 0.0
    mem: float = 0.0


def _pct(text: str) -> float:
    """docker prints "--" for starting, restarting, or paused containers."""
    try:
        return float(text.rstrip("%"))
    except ValueError:
        return 0.0


def _mib(usage: str) -> float:
    m = re.match(r"([\d.]+)\s*([a-zA-Z]+)", usage.split("/")[0].strip())
    return float(m.group(1)) * _UNITS.get(m.group(2).lower(), 0) if m else 0.0


def _sessions(projects: set[str]) -> Callable[[Session], _SessionMap]:
    def q(db: Session) -> _SessionMap:
        # Oldest first, so the newest sandbox row wins when a project has several.
        rows = db.execute(
            select(DBSandbox.compose_project, DBSession.id, DBSession.status, DBSession.updated_at)
            .join(DBSession, DBSession.id == DBSandbox.session_id)
            .where(DBSandbox.compose_project.in_(projects))
            .order_by(DBSandbox.updated_at),
        )
        return {cp: (sid, str(getattr(st, "value", st)), up) for cp, sid, st, up in rows if cp is not None}
    return q


def _age(ts: datetime | None) -> str:
    if ts is None:
        return "?"
    secs = (datetime.now(UTC) - (ts if ts.tzinfo else ts.replace(tzinfo=UTC))).total_seconds()
    return f"{secs / 3600:.1f}h" if secs >= 3600 else f"{secs / 60:.0f}m"


async def _collect() -> dict[str, _Project] | str:
    ps = await sh("docker", "ps", "--format", '{{.Names}}\t{{.Label "com.docker.compose.project"}}\t{{.Status}}')
    if ps.startswith("(error"):
        return ps
    project_of: dict[str, str] = {}
    status_of: dict[str, str] = {}
    for line in ps.splitlines():
        name, proj, status = (line.split("\t") + ["", ""])[:3]
        project_of[name] = proj or _NO_PROJECT
        status_of[name] = status
    stats = await sh("docker", "stats", "--no-stream", "--format", "{{json .}}", timeout=60)
    if stats.startswith("(error"):
        return stats
    per: dict[str, _Project] = defaultdict(_Project)
    for line in stats.splitlines():
        s = json.loads(line)
        name = s.get("Name", "?")
        c = _Container(name, _pct(s.get("CPUPerc", "")), _mib(s.get("MemUsage", "")),
                       int(s.get("PIDs") or 0) if str(s.get("PIDs", "")).isdigit() else 0,
                       status_of.get(name, ""))
        p = per[project_of.get(name, _NO_PROJECT)]
        p.cpu += c.cpu
        p.mem += c.mem
        p.pids += c.pids
        p.containers.append(c)
    return per


async def run_docker(inp: HostDockerInput, ctx: ToolContext) -> ToolResult:
    per = await _collect()
    if isinstance(per, str):
        return ToolResult.text(per, is_error=True)
    db_err = None
    try:
        sess = await run_db(_sessions({p for p in per if p.startswith(COMPOSE_PROJECT_PREFIX)}))
    except Exception as e:  # noqa: BLE001 - DB is optional context here
        sess, db_err = {}, str(e)[:200]

    def state(proj: str) -> str:
        if proj in sess:
            return sess[proj][1]
        return "no-session-row (orphan?)" if proj.startswith(COMPOSE_PROJECT_PREFIX) else "not-hypergolic"

    def label(proj: str) -> str:
        if proj not in sess:
            return state(proj)
        sid, st, up = sess[proj]
        return f"session {sid} {st}, last update {_age(up)} ago"

    items = sorted(per.items(), key=lambda kv: -kv[1].cpu)
    if inp.match:
        items = [(p, g) for p, g in items if inp.match in p or inp.match in label(p)]
    n = sum(len(g.containers) for _, g in items)
    out = [
        f"{n} running containers in {len(items)} compose projects: "
        f"cpu {sum(g.cpu for _, g in items):.0f}% (of one core), mem {sum(g.mem for _, g in items):,.0f}MiB",
    ]
    by_state: dict[str, _StateTotal] = defaultdict(_StateTotal)
    for proj, g in items:
        t = by_state[state(proj)]
        t.projects += 1
        t.cpu += g.cpu
        t.mem += g.mem
    out.append("by session state: " + "; ".join(
        f"{st} x{t.projects}: cpu {t.cpu:.0f}% mem {t.mem:,.0f}MiB"
        for st, t in sorted(by_state.items(), key=lambda kv: -kv[1].mem)
    ))
    if db_err:
        out.append(f"(db lookup failed: {db_err})")
    out.append("\nproject  cpu%  memMiB  pids  containers  session")
    for proj, g in items:
        out.append(f"  {proj:<36} {g.cpu:6.1f} {g.mem:8,.0f} {g.pids:5} {len(g.containers):3}  {label(proj)}")
        if inp.containers:
            for c in sorted(g.containers, key=lambda c: -c.cpu):
                out.append(f"      {c.name:<40} {c.cpu:6.1f} {c.mem:8,.0f} {c.pids:5}  {c.status}")
    return ToolResult.text("\n".join(out))


host_docker_tool = Tool(
    id="host_docker",
    name="Host Docker",
    description=(
        "Read-only `docker stats` snapshot grouped by compose project (one per sandbox), "
        "joined to the owning session's status and last-update age; flags orphans. "
        "Shows how much CPU/RAM idle or concluded sessions' sandboxes hold"
    ),
    input_schema=HostDockerInput,
    run=run_docker,
    approval="ALLOW",
    tags=["docker", "containers", "sandbox", "orbstack", "cpu", "memory", "stats", "idle", "orphan", "sessions", "diagnose"],
)
