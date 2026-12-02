import asyncio
import json
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from hypergolic.commands.argv import positional
from hypergolic.config.settings import settings
from hypergolic.harness.primitives.approval import always
from hypergolic.harness.primitives.eval_behavior import always_conduct
from hypergolic.harness.primitives.results import (
    CommandExample,
    CommandResult,
    InputSchema,
)
from hypergolic.harness.primitives.tool import HOST, Tool, ToolContext
from hypergolic.json_types import JsonObject

if TYPE_CHECKING:
    from sqlalchemy.engine import Engine


class HistoryInput(InputSchema):
    query: str
    as_json: bool = False


class HistoryOutput(InputSchema):
    columns: list[str] = []
    rows: list[JsonObject] = []
    rowcount: int | None = None


def _get_engine_for_query() -> Engine:
    """A fresh read-only engine per call, so the read-only setting never
    leaks into the app's main engine. Read-only rides the server connection
    options: a SET on a cursor would open an implicit transaction that the
    pool's reset rolls back, silently undoing it."""
    from sqlalchemy import create_engine
    from sqlalchemy.pool import NullPool

    from hypergolic.db.engine import sync_url

    return create_engine(
        sync_url(settings.HYPERGOLIC_DATABASE_URL),
        poolclass=NullPool,
        connect_args={"options": "-c default_transaction_read_only=on"},
    )


def _jsonable(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, bytes):
        try:
            return value.decode("utf-8")
        except UnicodeDecodeError:
            return value.hex()
    return value


def _run_query_sync(query: str) -> dict[str, Any]:
    from sqlalchemy import text

    engine = _get_engine_for_query()
    try:
        with engine.connect() as conn:
            result = conn.execute(text(query))
            if result.returns_rows:
                columns = list(result.keys())
                rows = [
                    {col: _jsonable(val) for col, val in zip(columns, row, strict=True)}
                    for row in result.fetchall()
                ]
                return {"columns": columns, "rows": rows}
            return {"rowcount": result.rowcount}
    finally:
        engine.dispose()


_SCHEMA_ERRORS = ("UndefinedColumn", "UndefinedTable")


def _schema_sync() -> str:
    from sqlalchemy import inspect

    engine = _get_engine_for_query()
    try:
        inspector = inspect(engine)
        return "\n".join(
            f"{table}: {', '.join(c['name'] for c in inspector.get_columns(table))}"
            for table in sorted(inspector.get_table_names())
            if table != "alembic_version"
        )
    finally:
        engine.dispose()


def _names_schema(error: Exception) -> bool:
    return type(getattr(error, "orig", None)).__name__ in _SCHEMA_ERRORS


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        return json.dumps(value, separators=(",", ":"), default=str)
    return value.replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n")


def _tsv(payload: dict[str, Any]) -> str:
    if "rowcount" in payload:
        return f"rowcount: {payload['rowcount']}"
    cols = payload["columns"]
    lines = ["\t".join(cols)]
    lines += ["\t".join(_cell(row[c]) for c in cols) for row in payload["rows"]]
    return "\n".join(lines) if payload["rows"] else lines[0] + "\n(0 rows)"


async def run_history(inp: HistoryInput, _ctx: ToolContext) -> CommandResult:
    try:
        payload = await asyncio.to_thread(_run_query_sync, inp.query)
    except Exception as e:
        message = f"{type(e).__name__}: {e}"
        if _names_schema(e):
            try:
                message += "\n\nSchema:\n" + await asyncio.to_thread(_schema_sync)
            except Exception as lookup:
                message += f"\n\nSchema lookup failed: {type(lookup).__name__}: {lookup}"
        return CommandResult.fail(message)
    stdout = json.dumps(payload, default=str) if inp.as_json else _tsv(payload)
    return CommandResult(stdout=stdout, data=payload)


history_command = Tool(
    id="history",
    tags=["sql", "database", "analytics", "telemetry", "sessions", "transcripts",
        "approvals", "usage", "evidence"],
    name="History",
    description=(
        "Query Hypergolic's own database of sessions, messages, tool calls, and "
        "approvals with SQL"
    ),
    usage="history <sql...> [--json]",
    guidance="""\
Read-only. Prints escaped TSV unless `--json`. Cast json columns `::jsonb` for jsonb functions.
Key columns:
- sessions: id, parent_id, role, project_id, status, description, dispatch_prompt, created_at
- messages: session_id, sequence, role, content, usage, created_at
  content is [{type: text|thinking|tool_use|tool_result, ...}]
- tool_invocations: id, session_id, tool_name, params, status, exit_code, stdout, stdout_size, stderr, started_at
  One row per call. status: ok|error|denied|running|awaiting_approval|unknown
  Commands run inside `cmd` set parent_id and store what the tool printed, capped at 16K chars (stdout_size is the full length).
  The model's own calls set tool_use_id; what the model saw is in messages:
    join messages m on m.session_id = ti.session_id cross join json_array_elements(m.content) b
    where b->>'tool_use_id' = ti.tool_use_id; b->'content' is a list of text blocks, or a plain string on older rows
- tool_approvals: invocation_id, approved, decided_by, denial_reason
- approval_events: request_id, tool_name, kind, detail
""",
    input_schema=HistoryInput,
    output_schema=HistoryOutput,
    examples=[
        CommandExample(
            command=(
                "history 'select tool_name, count(*) c from tool_invocations "
                "where parent_id is not null group by 1 order by c desc'"
            ),
            note="Which capability actually gets used, ranked.",
        ),
        CommandExample(
            command=(
                "history 'select id, role from sessions order by created_at "
                "desc limit 5' --json | jq .rows"
            ),
        ),
    ],
    domain=HOST,
    # Read-only and therefore safe to leave ungated, which is the whole point:
    # anything auto-approved is reachable by any code running in the sandbox, so
    # the decision has to be deliberate rather than a default.
    approval=always("ALLOW"),
    eval_behavior=always_conduct,
    argv=positional(joined="query", bools={"json"}, remap={"json": "as_json"}),
    run=run_history,
)

history_tool = history_command
