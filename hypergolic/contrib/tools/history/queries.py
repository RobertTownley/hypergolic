import re
from datetime import UTC, datetime, timedelta
from typing import Any, LiteralString, NamedTuple, cast

from psycopg import sql

from hypergolic.commands.parsers import UsageError
from hypergolic.contrib.tools.history.connection import Read, connect
from hypergolic.contrib.tools.history.models import (
    BLOCK_TYPES,
    COUNT_KEYS,
    SUBCOMMANDS,
    HistoryInput,
)

_DURATION = re.compile(r"(\d+)([mhdw])")
_UNITS = {"m": "minutes", "h": "hours", "d": "days", "w": "weeks"}


def _since(value: str | None) -> datetime | None:
    if value is None:
        return None
    if m := _DURATION.fullmatch(value.strip()):
        return datetime.now(UTC) - timedelta(**{_UNITS[m[2]]: int(m[1])})
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as e:
        raise UsageError(f"--since takes 30m, 6h, 2d, 1w, or an ISO date; got {value!r}.") from e
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _seq_ranges(value: str | None) -> tuple[list[int], list[int]]:
    lo: list[int] = []
    hi: list[int] = []
    for part in (value or "").split(","):
        if not part.strip():
            continue
        a, _, b = part.partition("-")
        try:
            lo.append(int(a))
            hi.append(int(b) if b else int(a))
        except ValueError as e:
            raise UsageError(f"--seq takes ranges like 12-40,174; got {value!r}.") from e
    return lo, hi


def _resolve(q: Read, table: str, ident: str | None) -> str | None:
    if ident is None:
        return None
    found = q(
        sql.SQL(
            "select id from {} where id = %(id)s or id ilike %(pat)s "
            "order by id = %(id)s desc limit 2"
        ).format(sql.Identifier(table)),
        {"id": ident, "pat": f"{_like_escape(ident)}%"},
    )["rows"]
    if not found:
        raise UsageError(f"no {table[:-1].replace('_', ' ')} matches {ident!r}.")
    if len(found) > 1 and found[0]["id"] != ident:
        raise UsageError(f"{ident!r} matches more than one id; give more of it.")
    return found[0]["id"]


def _like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


_BLOCKS = "cross join lateral history_blocks_v2(m.content) with ordinality b(type, body, tool_use_id, n)"

_SEEN = f"""\
left join lateral (select b.body from messages m
{_BLOCKS}
where nullif(t.stdout, '') is null and t.tool_use_id is not null
  and m.session_id = t.session_id and strpos(m.content::text, t.tool_use_id) > 0
  and b.type = 'tool_result' and b.tool_use_id = t.tool_use_id
limit 1) seen on true"""

_OUT = "coalesce(nullif(t.stdout, ''), seen.body, t.stderr)"
_OUT_CHARS = "coalesce(nullif(t.stdout_size, 0), length(seen.body), t.stdout_size)"


def _sessions(inp: HistoryInput, q: Read) -> dict[str, Any]:
    params = {
        "project": inp.project, "parent": _resolve(q, "sessions", inp.parent),
        "roots": inp.roots,
        "role": inp.role, "model": inp.model, "status": inp.status, "since": _since(inp.since),
        "match": None if inp.match is None else f"%{_like_escape(inp.match)}%",
        "limit": inp.limit, "chars": inp.max_chars or 160,
    }
    return q("""\
select s.id, s.parent_id, s.role, s.model, s.status, s.project_id as project, s.created_at as created,
  (select count(*) from messages m where m.session_id = s.id and m.role = 'assistant') as turns,
  left(s.description, %(chars)s) as description, count(*) over () as _total
from sessions s
where (%(project)s::text is null or s.project_id = %(project)s)
  and (%(parent)s::text is null or s.parent_id = %(parent)s)
  and (not %(roots)s or s.parent_id is null)
  and (%(role)s::text is null or s.role = %(role)s)
  and (%(model)s::text is null or s.model = %(model)s)
  and (%(status)s::text is null or s.status = %(status)s)
  and (%(since)s::timestamptz is null or s.created_at >= %(since)s)
  and (%(match)s::text is null or s.id ilike %(match)s or s.description ilike %(match)s
    or s.dispatch_prompt ilike %(match)s)
order by s.created_at desc limit %(limit)s""", params)


def _messages(inp: HistoryInput, q: Read) -> dict[str, Any]:
    if not inp.query:
        raise UsageError("messages expects a session id.")
    lo, hi = _seq_ranges(inp.seq)
    blocks = [b.strip() for b in inp.blocks.split(",") if b.strip()]
    if unknown := set(blocks) - set(BLOCK_TYPES):
        raise UsageError(f"--blocks takes {','.join(BLOCK_TYPES)}; got {sorted(unknown)}.")
    params = {
        "sid": _resolve(q, "sessions", inp.query), "lo": lo, "hi": hi, "role": inp.role,
        "blocks": blocks, "since": _since(inp.since), "limit": inp.limit,
        "chars": inp.max_chars or 1000,
    }
    return q(f"""\
select m.sequence as seq, m.role, b.type, length(b.body) as chars,
  left(b.body, %(chars)s) as body, count(*) over () as _total
from messages m
{_BLOCKS}
where m.session_id = %(sid)s
  and (cardinality(%(lo)s::int[]) = 0 or exists (
    select 1 from unnest(%(lo)s::int[], %(hi)s::int[]) r(lo, hi)
    where m.sequence between r.lo and r.hi))
  and (%(role)s::text is null or m.role = %(role)s)
  and b.type = any(%(blocks)s::text[])
  and (%(since)s::timestamptz is null or m.created_at >= %(since)s)
order by m.sequence, b.n limit %(limit)s""", params)


_CALL_WHERE: LiteralString = """\
where (%(sid)s::text is null or t.session_id = %(sid)s)
  and (%(tool)s::text is null or t.tool_name = %(tool)s)
  and (%(status)s::text is null or t.status = %(status)s)
  and (%(since)s::timestamptz is null or t.started_at >= %(since)s)
  and (%(match)s::text is null or t.params::text ilike %(match)s
    or t.stdout ilike %(match)s or t.stderr ilike %(match)s)"""


def _call_params(inp: HistoryInput, q: Read) -> dict[str, Any]:
    return {
        "sid": _resolve(q, "sessions", inp.session), "tool": inp.tool, "status": inp.status,
        "since": _since(inp.since), "limit": inp.limit,
        "match": None if inp.match is None else f"%{_like_escape(inp.match)}%",
    }


def _calls(inp: HistoryInput, q: Read) -> dict[str, Any]:
    where, params = _CALL_WHERE, _call_params(inp, q)
    if inp.count_by:
        keys = [k.strip() for k in inp.count_by.split(",") if k.strip()]
        if not keys or set(keys) - COUNT_KEYS.keys():
            raise UsageError(f"--count-by takes {','.join(COUNT_KEYS)}; got {inp.count_by!r}.")
        cols = sql.SQL(", ").join(
            sql.SQL("t.{} as {}").format(sql.Identifier(COUNT_KEYS[k]), sql.Identifier(k))
            for k in keys
        )
        group = sql.SQL(", ").join(sql.Literal(i + 1) for i in range(len(keys)))
        return q(
            sql.SQL(
                "select {cols}, count(*) as n, count(*) over () as _total "
                "from tool_invocations t {where} group by {group} "
                "order by n desc limit %(limit)s"
            ).format(cols=cols, where=sql.SQL(where), group=group),
            params,
        )
    params["chars"] = inp.max_chars or 160
    return q(f"""\
select t.started_at as started, t.session_id as session, t.id, t.tool_name as tool, t.status,
  t.exit_code as exit, left(t.params::text, %(chars)s) as params, {_OUT_CHARS} as out_chars,
  left({_OUT}, %(chars)s) as out_head, t._total
from (select t.*, count(*) over () as _total from tool_invocations t {where}
  order by t.started_at desc limit %(limit)s) t
{_SEEN}
order by t.started_at desc""", params)


def _invocation(inp: HistoryInput, q: Read) -> dict[str, Any]:
    if not inp.query:
        raise UsageError("invocation expects a tool invocation id.")
    params = {"id": _resolve(q, "tool_invocations", inp.query), "chars": inp.max_chars or 4000}
    return q(f"""\
select t.id, t.session_id as session, t.parent_id, t.tool_name as tool, t.status,
  t.exit_code as exit, t.started_at as started, t.finished_at as finished, t.params,
  {_OUT_CHARS} as stdout_size, left(coalesce(nullif(t.stdout, ''), seen.body), %(chars)s) as stdout,
  left(t.stderr, %(chars)s) as stderr, a.approved, a.decided_by, a.denial_reason
from tool_invocations t
{_SEEN}
left join lateral (select * from tool_approvals ta where ta.invocation_id = t.id
  order by ta.created_at desc limit 1) a on true
where t.id = %(id)s""", params)


_SEARCH_FILTERS = """\
  and (%(sid)s::text is null or m.session_id = %(sid)s)
  and (%(role)s::text is null or m.role = %(role)s)
  and (%(since)s::timestamptz is null or m.created_at >= %(since)s)
  and not coalesce(m.session_id = %(me)s and strpos(m.content::text, %(use)s) > 0, false)"""

_RANK_POOL = 5000

_HEADLINE = (
    "ts_headline('english', left(history_text_v2(h.content), 100000), h.q, "
    "'MaxFragments=2, MaxWords=18, MinWords=6, StartSel=«, StopSel=», FragmentDelimiter=\" … \"')"
)


def _half_life(value: str) -> float | None:
    if value.strip() == "0":
        return None
    if m := _DURATION.fullmatch(value.strip()):
        return timedelta(**{_UNITS[m[2]]: int(m[1])}).total_seconds()
    raise UsageError(f"--half-life takes 0, 30m, 6h, 2d, or 1w; got {value!r}.")


def _by_session(hits: str, best: str, extra: str = "") -> str:
    return f"""\
select h.session_id as session, count(*) as hits, {best} as best, min(h.sequence) as first_seq,{extra}
  max(h.sequence) as last_seq, max(h.created_at) as last, left(s.description, 80) as description,
  count(*) over () as _total
from ({hits}) h join sessions s on s.id = h.session_id
group by h.session_id, s.description
order by {"best desc" if best != "null" else "hits desc"}, last desc limit %(limit)s"""


def _ranked(inp: HistoryInput, q: Read, params: dict[str, Any]) -> dict[str, Any]:
    hits = f"""\
select m.session_id, m.sequence, m.role, m.created_at, m.content, w.q, m.matched,
  ts_rank_cd(m.search_tsv, w.q, 2 | 32) * coalesce(0.25 + 0.75 * exp(-ln(2)
    * extract(epoch from now() - m.created_at) / %(half_life)s::float8), 1) as rank
from (select m.*, count(*) over () as matched from messages m, websearch_to_tsquery('english', %(terms)s) w(q)
  where m.search_tsv @@ w.q
{_SEARCH_FILTERS}
  order by m.created_at desc limit {_RANK_POOL}) m, websearch_to_tsquery('english', %(terms)s) w(q)"""
    if inp.by_session:
        query = _by_session(hits, "round(max(h.rank)::numeric, 3)", " max(h.matched) as matched,")
        return _pooled(q(cast(LiteralString, query), params))
    return _pooled(q(cast(LiteralString, f"""\
select h.session_id as session, h.sequence as seq, h.role, h.created_at as created,
  round(h.rank::numeric, 3) as rank, {_HEADLINE} as snippet, h.matched, h._total
from (select *, count(*) over () as _total from ({hits}) x order by rank desc limit %(limit)s) h
order by h.rank desc"""), params))


def _pooled(result: dict[str, Any]) -> dict[str, Any]:
    matched = [r.pop("matched") for r in result["rows"]]
    result["columns"] = [c for c in result["columns"] if c != "matched"]
    if matched and matched[0] > _RANK_POOL:
        result["pool"] = f"; ranked the newest {_RANK_POOL} of {matched[0]} matches"
    return result


def _literal(inp: HistoryInput, q: Read, params: dict[str, Any]) -> dict[str, Any]:
    if inp.regex:
        hit, pos = "~* %(pat)s", "regexp_instr(h.t, %(pat)s, 1, 1, 0, 'i')"
        params["pat"] = inp.query
    else:
        hit, pos = "ilike %(pat)s", "strpos(lower(h.t), lower(%(raw)s))"
        params["pat"] = f"%{_like_escape(inp.query)}%"
    hits = f"""\
select m.session_id, m.sequence, m.role, m.created_at, m.content from messages m
where history_text_v2(m.content) {hit}
{_SEARCH_FILTERS}"""
    if inp.by_session:
        return q(cast(LiteralString, _by_session(hits, "null")), params)
    return q(f"""\
select h.session_id as session, h.sequence as seq, h.role, h.created_at as created,
  substr(h.t, greatest({pos} - %(ctx)s, 1), %(width)s) as snippet, h._total
from (select x.*, history_text_v2(x.content) as t from (select *, count(*) over () as _total
  from ({hits}) y order by created_at desc, sequence desc limit %(limit)s) x) h
order by h.created_at desc, h.sequence desc""", params)


class Caller(NamedTuple):
    session_id: str | None = None
    tool_use_id: str | None = None


def _search(inp: HistoryInput, q: Read, caller: Caller) -> dict[str, Any]:
    if not inp.query.strip():
        raise UsageError("search expects terms.")
    literal = inp.exact or inp.regex
    if literal and inp.half_life is not None:
        raise UsageError("--half-life only applies to ranked search, not --exact or --regex.")
    params: dict[str, Any] = {
        "terms": inp.query, "raw": inp.query, "sid": _resolve(q, "sessions", inp.session),
        "role": inp.role, "since": _since(inp.since), "limit": inp.limit,
        "ctx": inp.context, "width": 2 * inp.context + len(inp.query),
        "half_life": _half_life(inp.half_life or "14d"),
        "me": caller.session_id, "use": caller.tool_use_id,
    }
    if literal:
        return _literal(inp, q, params)
    parsed = q("select websearch_to_tsquery('english', %(terms)s)::text as q", params)["rows"][0]["q"]
    if parsed:
        result = _ranked(inp, q, params)
        if result["rows"]:
            result["note"] = f"ranked query: {parsed}{result.pop('pool', '')}"
            return result
    result = _literal(inp, q, params)
    result["note"] = f"no ranked matches for {parsed or 'stopwords only'}; showing exact matches"
    return result


_SCHEMA = """\
select c.table_name as table, c.column_name as column, c.data_type as type
from information_schema.columns c
where c.table_schema = 'public' and c.table_name <> 'alembic_version'
  and (%(table)s::text is null or c.table_name = %(table)s)
order by c.table_name, c.ordinal_position"""


def _schema(inp: HistoryInput, q: Read) -> dict[str, Any]:
    return q(_SCHEMA, {"table": inp.query or None})


def schema_summary() -> str:
    with connect() as q:
        rows = q(_SCHEMA, {"table": None})["rows"]
    tables: dict[str, list[str]] = {}
    for r in rows:
        tables.setdefault(r["table"], []).append(r["column"])
    return "\n".join(f"{t}: {', '.join(cols)}" for t, cols in tables.items())


_COMPARE_META = """\
with recursive tree as (
  select id, id as root_id from sessions where id = any(%(sids)s::text[])
  union all
  select s.id, t.root_id from sessions s join tree t on s.parent_id = t.id
)
select
  s.id as session,
  s.project_id as project,
  s.role,
  s.model,
  s.status,
  (select count(*) from messages m where m.session_id = s.id and m.role = 'assistant') as turns,
  (select count(*) from messages m join tree t on t.id = m.session_id
    where t.root_id = s.id and m.role = 'assistant') as total_turns,
  (select count(*) from tree t where t.root_id = s.id and t.id <> s.id) as children,
  (select count(*) from messages m
    where m.session_id = s.id and m.role = 'user'
      and exists (
        select 1 from history_blocks_v2(m.content) b
        where b.kind = 'text'
          and not exists (
            select 1 from unnest(%(synth)s::text[]) p(prefix)
            where left(b.body, length(p.prefix)) = p.prefix
          )
      )) as user_msgs,
  (select count(*) from tool_invocations ti join tree t on t.id = ti.session_id
    where t.root_id = s.id and ti.parent_id is null) as tool_calls,
  (select count(*) from tool_invocations ti join tree t on t.id = ti.session_id
    where t.root_id = s.id and ti.parent_id is null and ti.status = 'error') as tool_errors,
  (select count(*) from tool_invocations ti join tree t on t.id = ti.session_id
    where t.root_id = s.id and ti.tool_name = 'land' and ti.status = 'ok') as lands,
  (select round(extract(epoch from (max(m.created_at) - min(m.created_at)))::numeric, 1)
    from messages m join tree t on t.id = m.session_id
    where t.root_id = s.id) as wall_secs,
  left(s.description, %(chars)s) as description
from sessions s
where s.id = any(%(sids)s::text[])"""

_COMPARE_USAGE = """\
with recursive tree as (
  select id, id as root_id, model from sessions where id = any(%(sids)s::text[])
  union all
  select s.id, t.root_id, s.model from sessions s join tree t on s.parent_id = t.id
)
select
  t.root_id,
  t.model,
  coalesce(sum((m.usage->>'input_tokens')::bigint), 0) as inp,
  coalesce(sum((m.usage->>'cache_read_input_tokens')::bigint), 0) as cr,
  coalesce(sum((m.usage->>'cache_creation_input_tokens')::bigint), 0) as cw,
  coalesce(sum((m.usage->>'output_tokens')::bigint), 0) as outp
from tree t
join messages m on m.session_id = t.id and m.usage is not null
group by t.root_id, t.model"""

_COMPARE_COLUMNS = [
    "session", "project", "role", "model", "status", "turns", "total_turns", "children",
    "user_msgs", "tool_calls", "tool_errors", "lands", "wall_secs",
    "input_tokens", "cache_read", "cache_write", "output_tokens", "cost_usd", "description",
]


def _compare(inp: HistoryInput, q: Read) -> dict[str, Any]:
    from hypergolic.analytics.queries import compute_cost
    from hypergolic.messages.types import (
        ARTIFACT_MESSAGE_PREFIX,
        CONVERSATION_SUMMARY_PREFIX,
        TURN_SUMMARY_PREFIX,
        UNSUMMARIZED_CONTENT_PREFIX,
    )

    raw_ids = inp.query.split()
    if len(raw_ids) < 2:
        raise UsageError("compare expects at least two session ids.")
    sids: list[str] = []
    for ident in raw_ids:
        resolved = _resolve(q, "sessions", ident)
        assert resolved is not None
        if resolved not in sids:
            sids.append(resolved)
    if len(sids) < 2:
        raise UsageError("compare expects at least two distinct session ids.")

    synth = [
        CONVERSATION_SUMMARY_PREFIX,
        TURN_SUMMARY_PREFIX,
        UNSUMMARIZED_CONTENT_PREFIX,
        ARTIFACT_MESSAGE_PREFIX,
    ]
    meta_rows = {
        r["session"]: r
        for r in q(_COMPARE_META, {"sids": sids, "chars": inp.max_chars or 80, "synth": synth})["rows"]
    }
    totals: dict[str, dict[str, Any]] = {
        sid: {"input_tokens": 0, "cache_read": 0, "cache_write": 0, "output_tokens": 0, "cost_usd": 0.0}
        for sid in sids
    }
    for row in q(_COMPARE_USAGE, {"sids": sids})["rows"]:
        bucket = totals[row["root_id"]]
        inp_t = int(row["inp"])
        cr_t = int(row["cr"])
        cw_t = int(row["cw"])
        out_t = int(row["outp"])
        bucket["input_tokens"] += inp_t
        bucket["cache_read"] += cr_t
        bucket["cache_write"] += cw_t
        bucket["output_tokens"] += out_t
        bucket["cost_usd"] += compute_cost(inp_t, out_t, cw_t, cr_t, row["model"])

    rows = []
    for sid in sids:
        m = meta_rows[sid]
        t = totals[sid]
        rows.append({
            "session": m["session"],
            "project": m["project"],
            "role": m["role"],
            "model": m["model"],
            "status": m["status"],
            "turns": m["turns"],
            "total_turns": m["total_turns"],
            "children": m["children"],
            "user_msgs": m["user_msgs"],
            "tool_calls": m["tool_calls"],
            "tool_errors": m["tool_errors"],
            "lands": m["lands"],
            "wall_secs": float(m["wall_secs"]) if m["wall_secs"] is not None else None,
            "input_tokens": t["input_tokens"],
            "cache_read": t["cache_read"],
            "cache_write": t["cache_write"],
            "output_tokens": t["output_tokens"],
            "cost_usd": round(t["cost_usd"], 4),
            "description": m["description"],
        })
    return {"columns": _COMPARE_COLUMNS, "rows": rows}


def _sql(inp: HistoryInput, q: Read) -> dict[str, Any]:
    if not inp.query.strip():
        raise UsageError("expects SQL or a subcommand: " + ", ".join(SUBCOMMANDS) + ".")
    return q(cast(LiteralString, inp.query))


_RUNNERS = {
    "sql": _sql, "sessions": _sessions, "messages": _messages, "calls": _calls,
    "invocation": _invocation, "compare": _compare, "schema": _schema,
}


def run(inp: HistoryInput, q: Read, caller: Caller) -> dict[str, Any]:
    if inp.command == "search":
        return _search(inp, q, caller)
    return _RUNNERS[inp.command](inp, q)
