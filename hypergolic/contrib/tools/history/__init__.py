import asyncio
import json
from typing import Any

import psycopg
from pydantic import BaseModel

from hypergolic.commands.parsers import ParseFn, UsageError, take_flags, validate
from hypergolic.contrib.tools.history.connection import ReaderError, connect
from hypergolic.contrib.tools.history.models import (
    SUBCOMMANDS,
    HistoryInput,
    HistoryOutput,
)
from hypergolic.contrib.tools.history.queries import Caller, run, schema_summary
from hypergolic.contrib.tools.history.render import tsv
from hypergolic.harness.primitives.approval import always
from hypergolic.harness.primitives.eval_behavior import always_conduct
from hypergolic.harness.primitives.results import CommandExample, CommandResult
from hypergolic.harness.primitives.tool import Tool, ToolContext

_SCHEMA_ERRORS = (psycopg.errors.UndefinedTable, psycopg.errors.UndefinedColumn)


def _run_sync(inp: HistoryInput, caller: Caller) -> dict[str, Any]:
    with connect() as q:
        return run(inp, q, caller)


async def run_history(inp: HistoryInput, ctx: ToolContext) -> CommandResult:
    caller = Caller(ctx.session.id, ctx.tool_use_id)
    try:
        payload = await asyncio.to_thread(_run_sync, inp, caller)
    except (UsageError, ReaderError) as e:
        return CommandResult.fail(str(e))
    except Exception as e:
        message = f"{type(e).__name__}: {e}"
        if isinstance(e, _SCHEMA_ERRORS):
            try:
                message += "\n\nSchema:\n" + await asyncio.to_thread(schema_summary)
            except Exception as lookup:
                message += f"\n\nSchema lookup failed: {type(lookup).__name__}: {lookup}"
        return CommandResult.fail(message)
    if inp.as_json:
        stdout = json.dumps(payload, default=str)
    else:
        stdout = tsv(payload, vertical=inp.command == "invocation")
    return CommandResult(stdout=stdout, data=payload)


_VALUES = {
    "since", "limit", "project", "parent", "role", "model", "status", "match", "session", "tool",
    "seq", "blocks", "count_by", "context", "max_chars", "half_life",
}
_BOOLS = {"json", "roots", "regex", "exact", "by_session"}


def history_argv(model: type[BaseModel] | None) -> ParseFn:
    assert model is not None

    def parse(args: list[str]) -> BaseModel | None:
        if args and args[0].lower() in SUBCOMMANDS:
            command, rest = args[0].lower(), args[1:]
        else:
            command, rest = "sql", args
        if command == "sql":
            flags, tail = take_flags(rest, bools={"json"})
            payload: dict[str, Any] = {"query": " ".join(tail)}
        else:
            flags, tail = take_flags(rest, bools=_BOOLS, values=_VALUES)
            if command in ("search", "compare"):
                tail = [" ".join(tail)] if tail else []
            if len(tail) > 1:
                raise UsageError(f"{command} takes at most one positional; got {tail!r}.")
            payload = {"query": tail[0] if tail else ""}
        payload["command"] = command
        if flags.pop("json", False):
            payload["as_json"] = True
        payload.update(flags)
        return validate(model, payload)

    return parse


history_command = Tool(
    id="history",
    tags=["sql", "database", "analytics", "telemetry", "sessions", "transcripts",
        "approvals", "usage", "evidence", "search"],
    name="History",
    description="Search past sessions, messages, and tool calls, or run read-only SQL on them",
    usage=(
        "history sessions|messages <session>|calls|invocation <id>|search <terms>|"
        "compare <s1> <s2> [...]|schema [table]|[sql] <query> [flags] [--json]"
    ),
    guidance="""\
Subcommands (ids accept a unique prefix):
* `sessions [--project P] [--parent ID | --roots] [--role R] [--model M] [--status S] [--match TEXT]`
* `messages <session> [--seq 12-40,174] [--role R] [--blocks text,tool_use,tool_result,thinking] [--max-chars N]`: one row per block; omits thinking by default
* `calls [--session ID] [--tool T] [--status S] [--match TEXT] [--count-by tool,status,session,exit]`
* `invocation <id> [--max-chars N]`: one call's params, output, and approval
* `search <terms> [--exact | --regex] [--by-session] [--session ID] [--role R] [--half-life 14d|0] [--context CHARS]`: messages, including tool results the model saw
  Default ranks full-text matches (web-search syntax: "phrase", -exclude, or) by relevance with recency decay; prose outranks tool output. It falls back to `--exact` when nothing ranks. `--exact` and `--regex` match substrings, newest first. `--by-session` groups hits per session. Search skips the message that issued it. Read a hit with `messages <session> --seq N`.
* `compare <s1> <s2> [...]`: side-by-side turns, children, wall time, tokens, cost, tool calls, and lands across each session's full descendant tree
* `schema [table]`: columns and types
Shared flags: `--since 30m|6h|2d|1w|ISO`, `--limit N` (default 20), `--json`. Long cells are cut; `chars` and `out_chars` give full lengths.
SQL: `history [sql] <query>`. One read-only statement, 30s timeout, 2,000-row cap. Cast json columns `::jsonb` for jsonb functions.
Key columns:
- sessions: id, parent_id, role, model, project_id, status, description, dispatch_prompt, created_at
- messages: session_id, sequence, role, content, usage, created_at, search_tsv
  content is [{type: text|thinking|tool_use|tool_result, ...}]
  history_text_v2(content) is the plain text (trigram-indexed for ilike and ~* when pg_trgm is installed); search_tsv is its weighted tsvector
  history_blocks_v2(content) returns (kind, body, tool_use_id) per block
- tool_invocations: id, session_id, tool_name, params, status, exit_code, stdout, stdout_size, stderr, started_at
  status: ok|error|denied|running|awaiting_approval|unknown. Commands inside `cmd` set parent_id; stdout is capped at 16K chars
  Top-level `cmd` calls store no stdout; `calls` and `invocation` read it from the matching tool_result
- tool_approvals: invocation_id, approved, decided_by, denial_reason
- approval_events: request_id, tool_name, kind, detail
""",
    input_schema=HistoryInput,
    output_schema=HistoryOutput,
    examples=[
        CommandExample(
            command="history calls --since 1d --status error --count-by tool",
            note="Which tools failed most today.",
        ),
        CommandExample(command="history search bind parameter error --since 1w --by-session"),
        CommandExample(command="history search --exact sqlite_master --role user"),
        CommandExample(command="history messages D27JWA --seq 40-60"),
        CommandExample(
            command=(
                "history 'select tool_name, count(*) c from tool_invocations "
                "where parent_id is not null group by 1 order by c desc'"
            ),
            note="Anything the subcommands don't cover.",
        ),
    ],
    # Read-only and therefore safe to leave ungated, which is the whole point:
    # anything auto-approved is reachable by any code running in the sandbox, so
    # the decision has to be deliberate rather than a default.
    approval=always("ALLOW"),
    eval_behavior=always_conduct,
    argv=history_argv,
    run=run_history,
)

history_tool = history_command
