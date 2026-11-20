"""Unified dispatch tool.

One ``dispatch`` tool starts a session from a prompt: a child cut from the
caller's tip (the default) or from a host branch (``base``, or another
``project``'s main), or a standalone session in any project; blocking
on its conclusion or returning as soon as it starts; optionally with /app,
/harness, /shared pinned to given refs or to a past session's recorded shas.
Sessions whose role declares ``dispatch_targets`` get the tool, up to
``App.max_dispatch_depth``, and at most ``Role.max_dispatches_per_session``
children of a role per parent; the ``role`` enum is those target role IDs,
computed at build time, and it defaults to generalist. ``evaluate`` shares
its code in :mod:`~hypergolic.contrib.tools.child_session`.
"""
from __future__ import annotations

from enum import Enum
from typing import Iterable

from pydantic import Field

from hypergolic.commands.argv import dispatch_argv
from hypergolic.contrib.tools.child_session import StartInput, run_child_op, start_session
from hypergolic.harness.primitives.results import ToolResult
from hypergolic.harness.primitives.tool import Tool, ToolContext


_DISPATCH_RULES = """- The user can see your conversation, but strongly prefer to work autonomously
- Your parent's prompt is your specification — follow it precisely
- Be thorough but efficient
- Your repo is a fresh clone cut from your parent's branch at its committed tip when you were dispatched — you see exactly what the parent had committed, nothing it hadn't. Commit your work, then land it with `git push origin HEAD:<your base branch>`; your parent reviews the merge and accepts or rejects it. Never delete your branch
- Conclude "success" with a summary of what you did, or "failure" with the reason you couldn't
- When blocked on a question, `ask_user --to parent`, or `--to user` when it needs the user's judgment"""

DISPATCH_PROMPT = (
    "You are an agent dispatched to complete a task; your parent session waits until you conclude or end your turn.\n\n"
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

    DispatchRoleEnum = Enum(  # type: ignore[misc]
        "DispatchRoleEnum", {rid: rid for rid in role_ids}, type=str
    )

    class DispatchInput(StartInput):
        role: DispatchRoleEnum | None = None  # type: ignore[valid-type]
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
            "Start a session from a prompt. Default: a generalist child in its own "
            "sandbox on a branch cut from your committed tip (commit first — "
            "uncommitted work does not travel), blocking until it concludes or ends its turn "
            "(then it stays live for `dispatch --reply` or `dispatch --conclude`); its "
            "committed work survives for diff_child/merge_child. project runs it in "
            "another project, cut from that project's main; base cuts it from another "
            "host branch, which its lands then target. child=false starts a standalone "
            "session for the user and returns as soon as it starts. To run children in parallel, "
            "make several dispatch calls in one turn; each blocks, and the turn resumes when all return. "
            "A child can dispatch "
            "too, up to the app's nesting limit (3 sessions deep by default). pins root /app, /harness, /shared at past shas "
            "to test how the harness fares on a historical task. A waiting child "
            "that needs an approval returns the call early; answer with "
            "`dispatch --resume <request> --outcome approve|deny|escalate|mock|answer` "
            "(mock: the call does not run and the child gets --result as its result). "
            "A child's `ask_user --to parent` question returns the same way; answer it with "
            "`--outcome answer --message TEXT`, or escalate it to the user. "
            "`dispatch --reply <child> <text>` answers a child that ended its turn; "
            "`dispatch --conclude <child>` ends a child that is not running. Simulated sessions use `evaluate`. "
            "--strip-history-thinking, --truncate-token-threshold, --turn-compaction-floor-tokens "
            "and --shape-grep-output override those App settings for the new session, on top of a harness pin"
        ),
        input_schema=DispatchInput,
        argv=dispatch_argv,
        usage=(
            "dispatch [<role>] <prompt...> [--tier T] [--attach PATH] [--standalone] [--project P] [--base B] "
            "[--pins JSON] [--strip-history-thinking=BOOL] [--truncate-token-threshold=N] "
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
