"""Unified dispatch tool.

One ``dispatch`` tool starts a session from a prompt: a child cut from the
caller's tip (the default) or from a host branch (``base``, or another
``project``'s main), or a standalone session in any project; blocking
on its conclusion or returning as soon as it starts; optionally with /app,
and /harness pinned to given refs or to a past session's recorded shas.
Sessions whose role declares ``dispatch_targets`` get the tool, up to
``App.max_dispatch_depth``, and at most ``Role.max_dispatches_per_session``
children of a role per parent; the ``role`` enum is those target role IDs,
computed at build time, and it defaults to generalist. ``evaluate`` shares
its code in :mod:`~hypergolic.contrib.tools.child_session`.
"""
from __future__ import annotations

from collections.abc import Iterable
from enum import Enum

from pydantic import Field

from hypergolic.commands.argv import dispatch_argv
from hypergolic.contrib.tools.child_session import (
    StartInput,
    model_choices,
    model_description,
    run_child_op,
    start_session,
)
from hypergolic.harness.primitives.results import ToolResult
from hypergolic.harness.primitives.tool import Tool, ToolContext

_DISPATCH_RULES = """- The user can see your conversation, but strongly prefer to work autonomously
- Your parent's prompt is your specification — follow it precisely
- Be thorough but efficient
- Your repo is a fresh clone cut from your parent's branch at its committed tip when you were dispatched — you see exactly what the parent had committed, nothing it hadn't. Commit your work, then land it with `git push origin HEAD:<your base branch>`, adding one `-o description=<markdown line>` per line of what changed and why; your parent reviews the merge and accepts or rejects it. Never delete your branch
- When blocked on a question, `ask_user --to parent`, or `--to user` when it needs the user's judgment"""

DISPATCH_PROMPT = (
    "You are an agent dispatched to complete a task; your parent session waits until you end your turn.\n\n"
    + _DISPATCH_RULES
)


def build_dispatch_tool(
    available_role_ids: Iterable[str],
    receiver_can_read_files: bool = True,
) -> Tool | None:
    """Build a ``dispatch`` command bound to the given role set.

    ``receiver_can_read_files`` is False only when the project has no sandbox,
    in which case attached file references are reported as unreadable rather
    than silently inlined for a receiver that cannot open them.
    """
    role_ids = list(available_role_ids)
    if not role_ids:
        return None

    DispatchRoleEnum = Enum(
        "DispatchRoleEnum", {rid: rid for rid in role_ids}, type=str
    )

    ModelEnum = Enum("ModelEnum", model_choices(), type=str)

    class DispatchInput(StartInput):
        role: DispatchRoleEnum | None = None  # ty: ignore[incompatible-mutable-override]
        model: ModelEnum | None = Field(default=None, description=model_description())  # ty: ignore[incompatible-mutable-override]
        child: bool = Field(
            default=True,
            description="True: child cut from your committed tip, reviewable via diff_child/merge_child. False: standalone top-level session",
        )

    async def run_dispatch(inp: DispatchInput, ctx: ToolContext) -> ToolResult:
        op = await run_child_op(inp, ctx)
        if op is not None:
            return op
        return await start_session(
            inp, ctx, child=inp.child, conducted=False,
            dispatch_prompt=DISPATCH_PROMPT if inp.child else None,
            overrides=inp.set_values(), receiver_can_read_files=receiver_can_read_files,
        )

    return Tool(
        id="dispatch",
        tags=["subagent", "delegate", "parallel", "worker", "fan-out", "spawn", "session", "pins"],
        name="Dispatch",
        description=(
            "Start a child or standalone session from a prompt to delegate or parallelize work"
        ),
        guidance=(
            "Default: a generalist child in its own sandbox on a branch cut from your committed "
            "tip (commit first — uncommitted work does not travel), blocking until it concludes or "
            "ends its turn (then it stays live for `dispatch --reply` or `dispatch --conclude`); "
            "its committed work survives for diff_child/merge_child. `--project` runs it in "
            "another project cut from that project's main; `--base` cuts it from another host "
            "branch, which its lands then target. `--standalone` starts a top-level session for "
            "the user and returns immediately. Make several dispatch calls in one turn to run "
            "children in parallel (nesting limit: 3 deep by default). `--pins` roots /app "
            "and /harness at past shas. A waiting child that needs approval or asks via "
            "`ask_user --to parent` returns early; answer with `dispatch --resume <request> "
            "--outcome approve|deny|escalate|mock|answer` (`mock` skips execution and returns "
            "`--result`). `--reply <child> <text>` continues an idle child; `--conclude <child>` "
            "ends it. Simulated sessions use `evaluate`. `--truncate-token-threshold`, "
            "`--turn-compaction-floor-tokens`, and `--shape-grep-output` override App settings."
        ),
        input_schema=DispatchInput,
        argv=dispatch_argv,
        usage=(
            "dispatch [<role>] <prompt...> [--model M] [--attach PATH] [--standalone] [--project P] [--base B] "
            "[--pins JSON] [--truncate-token-threshold=N] "
            "[--turn-compaction-floor-tokens=N] [--shape-grep-output=BOOL] | dispatch --reply <child> <text...> | "
            "dispatch --conclude <child> [--keep-branch] | dispatch --resume <request> --outcome "
            "approve|deny|escalate|mock|answer [--message TEXT] [--result TEXT [--error]]"
        ),
        run=run_dispatch,
        requires_worktree=True,
    )


__all__ = [
    "DISPATCH_PROMPT",
    "build_dispatch_tool",
]
