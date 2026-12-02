"""``evaluate``: start and drive conducted (simulated) child sessions.

Shares ``dispatch``'s code in :mod:`~hypergolic.contrib.tools.child_session`;
differs in that every end of turn returns to the conductor (keeping the child
open across turns), its gated calls come to the conductor, it may take any
registered role, and ``role_prompt`` can replace that role's prompt.
The ID avoids the shell's ``eval`` builtin.
"""
from __future__ import annotations

from collections.abc import Iterable
from enum import Enum

from pydantic import Field

from hypergolic.commands.argv import evaluate_argv
from hypergolic.contrib.tools.approvals.paths import decide_read
from hypergolic.contrib.tools.child_session import (
    StartInput,
    model_choices,
    model_description,
    run_child_op,
    start_session,
)
from hypergolic.harness.primitives.results import ToolResult
from hypergolic.harness.primitives.tool import Tool, ToolContext
from hypergolic.pins.app_overrides import ROLE_PROMPTS
from hypergolic.tools.paths import resolve_path


def _read_role_prompt(path: str, ctx: ToolContext) -> str | ToolResult:
    if decide_read([path], ctx.session).decision != "ALLOW":
        return ToolResult.text(
            f"--role-prompt {path} is outside your readable paths; put it in your worktree", is_error=True,
        )
    try:
        return resolve_path(path, ctx.session).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return ToolResult.text(f"can't read --role-prompt {path}: {exc}", is_error=True)


def build_evaluate_tool(role_ids: Iterable[str], receiver_can_read_files: bool = True) -> Tool | None:
    """Build an ``evaluate`` command whose ``role`` enum is *role_ids* (every registered role)."""
    roles = list(dict.fromkeys(role_ids))
    if not roles:
        return None

    EvaluateRoleEnum = Enum(
        "EvaluateRoleEnum", {rid: rid for rid in roles}, type=str
    )

    ModelEnum = Enum("ModelEnum", model_choices(), type=str)

    class EvaluateInput(StartInput):
        role: EvaluateRoleEnum | None = None  # ty: ignore[incompatible-mutable-override]
        model: ModelEnum | None = Field(default=None, description=model_description())  # ty: ignore[incompatible-mutable-override]
        role_prompt: str | None = Field(
            default=None, description="Path to a file whose text replaces the child role's prompt",
        )

    async def run_evaluate(inp: EvaluateInput, ctx: ToolContext) -> ToolResult:
        op = await run_child_op(inp, ctx)
        if op is not None:
            return op
        overrides = inp.set_values()
        if inp.role_prompt is not None:
            text = _read_role_prompt(inp.role_prompt, ctx)
            if isinstance(text, ToolResult):
                return text
            overrides[ROLE_PROMPTS] = {inp.role_id: text}
        return await start_session(
            inp, ctx, child=True, conducted=True, dispatch_prompt=None, overrides=overrides,
            receiver_can_read_files=receiver_can_read_files,
        )

    return Tool(
        id="evaluate",
        tags=["eval", "simulation", "replay", "conduct", "benchmark", "pins"],
        name="Evaluate",
        description=(
            "Conduct a multi-turn simulated session where you play the user and external systems"
        ),
        guidance=(
            "A child like `dispatch`'s that stays open across turns, acting like a session the "
            "user started. Each end of turn returns to you; answer with `evaluate --reply <child> "
            "<text>`. Gated calls and questions return the same way; answer with "
            "`evaluate --resume <request> --outcome approve|deny|escalate|mock|answer` (`mock` "
            "skips execution and returns `--result`). `evaluate --conclude <child>` ends it. "
            "Takes any registered role (e.g. reviewer); `--role-prompt FILE` replaces that role's "
            "prompt with the file's text. `--project`, `--base`, `--pins`, `--model`, `--attach`, "
            "and the App setting flags work as in `dispatch`."
        ),
        input_schema=EvaluateInput,
        argv=evaluate_argv,
        usage=(
            "evaluate [<role>] <prompt...> [--model M] [--attach PATH] [--project P] [--base B] [--pins JSON] "
            "[--role-prompt FILE] [--truncate-token-threshold=N] "
            "[--turn-compaction-floor-tokens=N] [--shape-grep-output=BOOL] | evaluate --reply <child> <text...> | "
            "evaluate --conclude <child> [--keep-branch] | evaluate --resume <request> --outcome "
            "approve|deny|escalate|mock|answer [--message TEXT] [--result TEXT [--error]]"
        ),
        run=run_evaluate,
        requires_worktree=True,
    )


__all__ = ["build_evaluate_tool"]
