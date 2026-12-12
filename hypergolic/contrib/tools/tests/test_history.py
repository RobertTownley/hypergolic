import json
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest

from hypergolic.commands.parsers import UsageError
from hypergolic.config.settings import settings
from hypergolic.contrib.tools.history import HistoryInput, history_argv, run_history
from hypergolic.db.models import DBToolInvocation
from hypergolic.harness.primitives.tool import ToolContext
from hypergolic.invocations import invocation_rows
from tests._factories import build_session
from tests.conftest import make_message, make_project, make_session

_argv = history_argv(HistoryInput)


def _parse(argv: list[str]) -> HistoryInput:
    parsed = _argv(argv)
    assert isinstance(parsed, HistoryInput)
    return parsed


async def _run(query: str, as_json: bool = True):
    ctx = ToolContext(session=build_session(), broadcast=AsyncMock(), tool_id="history")
    result = await run_history(HistoryInput(query=query, as_json=as_json), ctx)
    return result, json.loads(result.stdout) if as_json and not result.is_error else None


async def _cli(*argv: str, sid: str = "s-1", tool_use_id: str | None = None):
    ctx = ToolContext(
        session=build_session(sid), broadcast=AsyncMock(), tool_id="history", tool_use_id=tool_use_id
    )
    result = await run_history(_parse([*argv, "--json"]), ctx)
    return result, json.loads(result.stdout) if not result.is_error else None


@pytest.mark.db
async def test_select_returns_columns_rows_iso_datetimes_and_json():
    make_project()
    sid = make_session(sid="s-h")
    make_message(sid, text="findable")

    result, payload = await _run(
        "SELECT s.id, s.created_at, m.content -> 0 ->> 'text' AS t "
        "FROM sessions s JOIN messages m ON m.session_id = s.id"
    )
    assert result.exit_code == 0
    [row] = payload["rows"]
    assert payload["columns"] == ["id", "created_at", "t"]
    assert (row["id"], row["t"]) == ("s-h", "findable")
    assert datetime.fromisoformat(row["created_at"])

    _, catalog = await _run("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    assert {"sessions", "messages"} <= {r["tablename"] for r in catalog["rows"]}


@pytest.mark.db
async def test_writes_are_rejected_without_leaking_read_only_onto_the_app():
    make_project()
    for query in [
        "INSERT INTO messages (id, session_id, role, content, created_at) VALUES ('x', 's', 'user', '[]', now())",
        "UPDATE sessions SET model = 'hacked'",
        "DROP TABLE sessions",
    ]:
        result, _ = await _run(query)
        assert result.is_error, query
    assert make_session(sid="s-after") == "s-after"


@pytest.mark.db
async def test_bad_sql_fails_with_the_error():
    for query in ["SELEKT * FROM nowhere", "SELECT * FROM does_not_exist"]:
        result, _ = await _run(query)
        assert result.is_error and result.stderr


@pytest.mark.db
async def test_a_missing_table_or_column_prints_the_schema():
    for query in ["SELECT title FROM sessions", "SELECT * FROM does_not_exist"]:
        result, _ = await _run(query)
        [line] = [ln for ln in result.stderr.splitlines() if ln.startswith("sessions: ")]
        assert "role" in line.split(", "), query
        assert "alembic_version" not in result.stderr


@pytest.mark.db
async def test_a_failed_schema_lookup_reports_both_errors():
    with patch("hypergolic.contrib.tools.history.schema_summary", side_effect=RuntimeError("down")):
        result, _ = await _run("SELECT * FROM does_not_exist")
    assert "UndefinedTable" in result.stderr
    assert "Schema lookup failed: RuntimeError: down" in result.stderr


@pytest.mark.db
async def test_a_syntax_error_omits_the_schema():
    result, _ = await _run("SELEKT 1")
    assert "Schema:" not in result.stderr


@pytest.mark.parametrize("payload, stdout", [
    ({"columns": ["x", "j", "n"], "rows": [{"x": "a\tb", "j": {"k": [1]}, "n": None}]}, 'x\tj\tn\na\\tb\t{"k":[1]}\t'),
    ({"columns": ["j"], "rows": [{"j": {"t": "a\nb"}}]}, 'j\n{"t":"a\\nb"}'),
    ({"columns": ["id"], "rows": []}, "id\n(0 rows)"),
    ({"rowcount": 3}, "rowcount: 3"),
])
async def test_default_output_is_escaped_tsv(payload, stdout):
    with patch("hypergolic.contrib.tools.history._run_sync", return_value=payload):
        result, _ = await _run("select ...", as_json=False)
    assert result.stdout == stdout
    assert result.data == payload


def test_jsonable_values():
    from decimal import Decimal

    from hypergolic.contrib.tools.history.connection import jsonable

    when = datetime(2025, 1, 2, 3, 4, 5, 678, tzinfo=UTC)
    assert [jsonable(v) for v in (when, Decimal("1.5"), b"hi", b"\xff", 7)] == [
        "2025-01-02T03:04:05+00:00", "1.5", "hi", "ff", 7]


def test_guidance_names_only_real_columns():
    from hypergolic.contrib.tools.history import history_command
    from hypergolic.db.models import Base

    tables = Base.metadata.tables
    listed = [
        line[2:].split(": ", 1)
        for line in history_command.guidance.splitlines()
        if line.startswith("- ")
    ]
    assert listed
    for table, columns in listed:
        assert set(columns.split(", ")) <= set(tables[table].columns.keys()), table


@pytest.mark.parametrize("argv, expected", [
    (["select", "1", "--json"], {"command": "sql", "query": "select 1", "as_json": True}),
    (["SHOW server_version"], {"command": "sql", "query": "SHOW server_version"}),
    (["sql", "select :true"], {"command": "sql", "query": "select :true"}),
    (["Messages", "abc", "--seq", "1-3", "--max-chars", "50"],
        {"command": "messages", "query": "abc", "seq": "1-3", "max_chars": 50}),
    (["calls", "--count-by", "tool,status", "--since", "2d"],
        {"command": "calls", "count_by": "tool,status", "since": "2d"}),
    (["sessions", "--roots", "--model", "opus", "--limit", "5"],
        {"command": "sessions", "roots": True, "model": "opus", "limit": 5}),
    (["compare", "D28T", "D2BK"], {"command": "compare", "query": "D28T D2BK"}),
])
def test_argv_routes_subcommands_and_bare_sql(argv, expected):
    parsed = _parse(argv).model_dump()
    assert {k: parsed[k] for k in expected} == expected


def test_argv_rejects_extra_positionals():
    with pytest.raises(UsageError):
        _parse(["messages", "a", "b"])


@pytest.mark.db
async def test_colons_and_percents_are_literal():
    result, payload = await _run("select ':true' a, '50%' b, 'ns:x' c")
    assert result.exit_code == 0
    assert payload["rows"] == [{"a": ":true", "b": "50%", "c": "ns:x"}]


@pytest.mark.db
async def test_multiple_statements_and_mode_switches_fail():
    make_project()
    for query in [
        "select 1; select 2",
        "commit; insert into sessions (id) values ('x')",
        "set default_transaction_read_only = off; commit; update sessions set model = 'x'",
        "set transaction read write",
        "select set_config('transaction_read_only', 'off', true)",
        "with w as (delete from sessions returning 1) select * from w",
    ]:
        result, _ = await _run(query)
        assert result.is_error, query


@pytest.mark.db
async def test_refuses_a_login_that_can_write():
    with patch.object(settings, "HYPERGOLIC_HISTORY_DATABASE_URL", settings.HYPERGOLIC_DATABASE_URL):
        result, _ = await _run("select 1")
    assert result.is_error and "SELECT-only" in result.stderr


async def test_an_unreachable_reader_login_explains_the_setup():
    unreachable = "host=127.0.0.1 port=1 dbname=x user=x connect_timeout=1"
    with patch("hypergolic.contrib.tools.history.connection.reader_url", return_value=unreachable):
        result, _ = await _run("select 1")
    assert result.is_error and "HYPERGOLIC_HISTORY_DATABASE_URL" in result.stderr


def _seed_transcript():
    make_project()
    make_session(sid="D27JWA563M0T", description="pain points")
    make_session(sid="KID000000AA", parent_id="D27JWA563M0T", role="researcher")
    make_message("D27JWA563M0T", text="why does :true fail?", sequence=1)
    make_message("D27JWA563M0T", role="assistant", sequence=2, content=[
        {"type": "thinking", "thinking": "hmm"},
        {"type": "tool_use", "id": "tu1", "name": "cmd", "input": {"command": "rg bind"}},
    ])
    make_message("D27JWA563M0T", sequence=3, content=[
        {"type": "tool_result", "tool_use_id": "tu1",
            "content": [{"type": "text", "text": "a bind parameter\u0000 here"}]},
    ])
    at = datetime(2025, 1, 1, tzinfo=UTC)
    for i, (tool, status) in enumerate([("cmd", "ok"), ("history", "error"), ("history", "error")]):
        invocation_rows.insert(DBToolInvocation(
            id=f"inv-{i}", session_id="D27JWA563M0T", tool_name=tool, params={"n": i},
            status=status, started_at=at.replace(second=i), stdout=f"out {i}",
        ))


@pytest.mark.db
async def test_sessions_and_messages_resolve_partial_ids():
    _seed_transcript()
    _, kids = await _cli("sessions", "--parent", "d27jwa")
    assert [r["id"] for r in kids["rows"]] == ["KID000000AA"]
    _, roots = await _cli("sessions", "--roots", "--match", "pain")
    assert [r["id"] for r in roots["rows"]] == ["D27JWA563M0T"]

    _, msgs = await _cli("messages", "d27jwa5", "--seq", "2-3")
    assert [(r["seq"], r["type"]) for r in msgs["rows"]] == [(2, "tool_use"), (3, "tool_result")]
    assert msgs["rows"][1]["body"] == "a bind parameter here"

    result, _ = await _cli("messages", "nope")
    assert result.is_error and "no session" in result.stderr


@pytest.mark.db
async def test_search_and_calls():
    _seed_transcript()
    _, hits = await _cli("search", "--exact", "BIND", "--context", "2")
    assert [(r["seq"], r["snippet"]) for r in hits["rows"]] == [(3, "a bind p"), (2, "g bind")]

    _, counts = await _cli("calls", "--count-by", "tool,status")
    assert counts["rows"][0] == {"tool": "history", "status": "error", "n": 2}

    _, page = await _cli("calls", "--limit", "1")
    assert (page["rows"][0]["id"], page["total"]) == ("inv-2", 3)

    _, one = await _cli("invocation", "inv-1")
    assert one["rows"][0]["stdout"] == "out 1"


@pytest.mark.db
async def test_an_escaped_null_in_text_survives_parsing():
    make_project()
    make_session(sid="S-ESC")
    make_message("S-ESC", text="mentions \\u0000 literally", sequence=1)
    make_message("S-ESC", text="real\u0000null and \\\\u0000", sequence=2)
    _, msgs = await _cli("messages", "S-ESC")
    assert [r["body"] for r in msgs["rows"]] == [
        "mentions \\u0000 literally", "realnull and \\\\u0000"]
    _, hits = await _cli("search", "literally")
    assert [r["seq"] for r in hits["rows"]] == [1]


@pytest.mark.db
async def test_calls_show_output_the_model_saw_when_stdout_is_empty():
    _seed_transcript()
    invocation_rows.insert(DBToolInvocation(
        id="inv-top", session_id="D27JWA563M0T", tool_name="cmd", tool_use_id="tu1",
        params={}, status="ok", started_at=datetime(2025, 1, 2, tzinfo=UTC), stdout="",
    ))
    _, page = await _cli("calls", "--limit", "1")
    assert page["rows"][0]["out_head"] == "a bind parameter here"
    assert page["rows"][0]["out_chars"] == len("a bind parameter here")
    _, one = await _cli("invocation", "inv-top")
    assert one["rows"][0]["stdout"] == "a bind parameter here"


@pytest.mark.db
async def test_ranked_search_prefers_prose_and_reports_the_query():
    make_project()
    make_session(sid="S-RANK", description="ranking")
    make_message("S-RANK", sequence=1, content=[{"type": "tool_result", "tool_use_id": "t",
        "content": " ".join(["sqlite_master noise"] * 50)}])
    make_message("S-RANK", sequence=2, text="relation sqlite_master does not exist")
    _, hits = await _cli("search", "sqlite_master", "relation")
    assert [r["seq"] for r in hits["rows"]] == [2]
    assert "«sqlite»" in hits["rows"][0]["snippet"]
    assert hits["note"] == "ranked query: 'sqlite' <-> 'master' & 'relat'"
    _, both = await _cli("search", "sqlite_master", "--half-life", "0")
    assert [r["seq"] for r in both["rows"]] == [2, 1]


@pytest.mark.db
async def test_search_falls_back_to_exact_and_groups_by_session():
    _seed_transcript()
    make_session(sid="S-OTHER", description="other")
    make_message("S-OTHER", text="another bind parameter", sequence=1)
    _, hits = await _cli("search", "aramet")
    assert {r["session"] for r in hits["rows"]} == {"D27JWA563M0T", "S-OTHER"}
    assert "showing exact matches" in hits["note"]
    _, grouped = await _cli("search", "bind", "parameter", "--by-session")
    assert {(r["session"], r["hits"]) for r in grouped["rows"]} == {
        ("D27JWA563M0T", 1), ("S-OTHER", 1)}
    result, _ = await _cli("search", "--exact", "bind", "--half-life", "1d")
    assert result.is_error and "--half-life" in result.stderr


@pytest.mark.db
async def test_unparseable_content_is_stored_without_search_text():
    make_project()
    make_session(sid="S-BAD")
    make_message("S-BAD", sequence=1, content={"not": "a list"})
    make_message("S-BAD", sequence=2, text="lone \ud83d surrogate")
    _, hits = await _cli("search", "--exact", "surrogate")
    assert hits["rows"] == [] or [r["seq"] for r in hits["rows"]] == [2]


@pytest.mark.db
def test_search_functions_resolve_under_a_restricted_search_path():
    from hypergolic.db.engine import get_engine

    with get_engine().connect() as conn:
        conn.exec_driver_sql("set search_path = pg_catalog")
        text = conn.exec_driver_sql(
            """select public.history_text_v2('[{"type": "text", "text": "x"}]'::json)"""
        ).scalar()
    assert text == "x"


@pytest.mark.db
async def test_ranked_search_says_when_matches_exceed_the_pool():
    from hypergolic.contrib.tools.history import queries

    make_project()
    make_session(sid="S-POOL")
    for i in range(3):
        make_message("S-POOL", sequence=i, text="pooled term")
    with patch.object(queries, "_RANK_POOL", 2):
        _, rows = await _cli("search", "pooled")
        _, grouped = await _cli("search", "pooled", "--by-session")
    assert rows["note"].endswith("; ranked the newest 2 of 3 matches")
    assert grouped["note"].endswith("; ranked the newest 2 of 3 matches")
    assert "matched" not in rows["columns"]


@pytest.mark.db
async def test_search_skips_the_message_that_issued_it():
    make_project()
    make_session(sid="S-ME")
    make_message("S-ME", sequence=1, text="earlier mention of zebrafish")
    make_message("S-ME", role="assistant", sequence=2, content=[{"type": "tool_use", "id": "toolu_now",
        "name": "cmd", "input": {"command": "history search zebrafish"}}])
    for argv in (["zebrafish"], ["--exact", "zebrafish"]):
        _, hits = await _cli("search", *argv, sid="S-ME", tool_use_id="toolu_now")
        assert [r["seq"] for r in hits["rows"]] == [1], argv
    _, unscoped = await _cli("search", "zebrafish")
    assert sorted(r["seq"] for r in unscoped["rows"]) == [1, 2]


@pytest.mark.db
async def test_tool_input_is_indexed_as_its_values():
    make_project()
    make_session(sid="S-TOOL")
    make_message("S-TOOL", role="assistant", sequence=1, content=[{"type": "tool_use", "id": "t",
        "name": "cmd", "input": {"container": "dev", "command": 'cd /app\nrg "needle"'}}])
    _, hits = await _cli("search", "rg needle")
    assert [r["seq"] for r in hits["rows"]] == [1]
    _, exact = await _cli("search", "--exact", "needle")
    assert '\\"' not in exact["rows"][0]["snippet"]
    assert 'rg "needle"' in exact["rows"][0]["snippet"]


@pytest.mark.db
async def test_sessions_filters_by_model_and_compare_rolls_up_subtrees():
    make_project()
    make_session(sid="CMP_OPUS_1", model="opus", description="source opus")
    make_session(sid="CMP_OPUS_REV", parent_id="CMP_OPUS_1", role="reviewer", model="haiku")
    make_session(sid="CMP_SONNET_1", model="sonnet", description="replay sonnet")

    t0 = datetime(2025, 1, 1, 0, 0, 0, tzinfo=UTC)
    t1 = datetime(2025, 1, 1, 0, 1, 30, tzinfo=UTC)
    make_message("CMP_OPUS_1", role="user", sequence=1, text="build it", created_at=t0)
    make_message(
        "CMP_OPUS_1",
        role="assistant",
        sequence=2,
        text="done",
        created_at=t1,
        usage={"input_tokens": 1000, "output_tokens": 200, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0},
    )
    make_message("CMP_OPUS_1", role="user", sequence=3, text="[Turn Summary]\nsummary", created_at=t1)
    make_message("CMP_OPUS_1", role="user", sequence=4, text="[Conversation Summary]\ncompact", created_at=t1)
    make_message(
        "CMP_OPUS_1",
        role="user",
        sequence=5,
        created_at=t1,
        content=[{"type": "tool_result", "tool_use_id": "t1", "content": "raw\u0000null"}],
    )
    make_message(
        "CMP_OPUS_REV",
        role="assistant",
        sequence=1,
        text="approved",
        created_at=t1,
        usage={"input_tokens": 500, "output_tokens": 100, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0},
    )
    make_message("CMP_SONNET_1", role="user", sequence=1, text="build it", created_at=t0)
    make_message(
        "CMP_SONNET_1",
        role="assistant",
        sequence=2,
        text="done",
        created_at=t0.replace(second=45),
        usage={"input_tokens": 2000, "output_tokens": 400, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0},
    )
    invocation_rows.insert(DBToolInvocation(
        id="cmp-inv-1", session_id="CMP_OPUS_1", tool_name="land", params={}, status="ok", started_at=t0,
    ))
    invocation_rows.insert(DBToolInvocation(
        id="cmp-inv-2", session_id="CMP_OPUS_REV", tool_name="cmd", params={}, status="error", started_at=t1,
    ))
    invocation_rows.insert(DBToolInvocation(
        id="cmp-inv-3",
        session_id="CMP_OPUS_REV",
        parent_id="cmp-inv-2",
        tool_name="history",
        params={},
        status="error",
        started_at=t1,
    ))

    _, filtered = await _cli("sessions", "--roots", "--model", "opus")
    assert [(r["id"], r["model"]) for r in filtered["rows"]] == [("CMP_OPUS_1", "opus")]

    _, compared = await _cli("compare", "cmp_opus_1", "cmp_sonnet")
    assert [r["session"] for r in compared["rows"]] == ["CMP_OPUS_1", "CMP_SONNET_1"]
    opus_row, sonnet_row = compared["rows"]
    assert (opus_row["turns"], opus_row["total_turns"], opus_row["children"]) == (1, 2, 1)
    assert (opus_row["user_msgs"], opus_row["tool_calls"], opus_row["tool_errors"], opus_row["lands"]) == (1, 2, 1, 1)
    assert opus_row["wall_secs"] == 90.0
    assert (opus_row["input_tokens"], opus_row["output_tokens"]) == (1500, 300)
    assert opus_row["cost_usd"] == pytest.approx(0.0081, abs=1e-4)
    assert sonnet_row["wall_secs"] == 45.0
    assert sonnet_row["cost_usd"] == pytest.approx(0.008, abs=1e-4)

    bad, _ = await _cli("compare", "CMP_OPUS_1")
    assert bad.is_error and "at least two" in bad.stderr

    dup, _ = await _cli("compare", "CMP_OPUS_1", "cmp_opus_1")
    assert dup.is_error and "distinct" in dup.stderr
