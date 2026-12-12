"""``evaluate``: start and drive conducted (simulated) child sessions.

Shares ``dispatch``'s code in :mod:`~hypergolic.contrib.tools.child_session`;
differs in that every end of turn returns to the conductor (keeping the child
open across turns), its gated calls come to the conductor, it may take any
registered role, and ``role_prompt`` can replace that role's prompt.
The ID avoids the shell's ``eval`` builtin.
"""
from __future__ import annotations

import asyncio
from collections.abc import Iterable, Sequence
from enum import Enum
from typing import TYPE_CHECKING, Any, cast

from pydantic import Field

from hypergolic.commands.argv import evaluate_argv
from hypergolic.contrib.tools.approvals.paths import decide_read
from hypergolic.contrib.tools.child_session import (
    StartInput,
    adapt_replay_effort,
    effort_choices,
    effort_description,
    model_choices,
    model_description,
    run_child_op,
    start_session,
)
from hypergolic.harness.primitives.eval_behavior import always_execute
from hypergolic.harness.primitives.results import ToolResult
from hypergolic.harness.primitives.tool import Tool, ToolContext
from hypergolic.pins.app_overrides import ROLE_PROMPTS
from hypergolic.tools.paths import resolve_path

if TYPE_CHECKING:
    from hypergolic.contrib.tools.child_session import PromptBlock

_PROMPT_BLOCK_TYPES = frozenset({"text", "image", "document"})


def _extract_opening_blocks(content: Sequence[Any]) -> list[PromptBlock]:
    return [
        cast("PromptBlock", block)
        for block in content
        if isinstance(block, dict) and block.get("type") in _PROMPT_BLOCK_TYPES
    ]


def _read_role_prompt(path: str, ctx: ToolContext) -> str | ToolResult:
    if decide_read([path], ctx.session).decision != "ALLOW":
        return ToolResult.text(
            f"--role-prompt {path} is outside your readable paths; put it in your workspace", is_error=True,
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
    EffortEnum = Enum("EffortEnum", effort_choices(), type=str)

    class EvaluateInput(StartInput):
        role: EvaluateRoleEnum | None = None  # ty: ignore[incompatible-mutable-override]
        model: ModelEnum | None = Field(default=None, description=model_description())  # ty: ignore[incompatible-mutable-override]
        effort: EffortEnum | None = Field(default=None, description=effort_description(replayable=True))  # ty: ignore[incompatible-mutable-override]
        replay: str | None = Field(
            default=None,
            description=(
                "Past session id (or unique prefix) to replay: inherits its opening prompt, "
                "project, role, model, effort, and recorded app sha; explicit flags override"
            ),
        )
        role_prompt: str | None = Field(
            default=None, description="Path to a file whose text replaces the child role's prompt",
        )

    def _hydrate_replay(
        inp: EvaluateInput,
    ) -> tuple[EvaluateInput, list[PromptBlock] | None] | ToolResult:
        from hypergolic.messages import message_rows
        from hypergolic.sessions import session_rows

        assert inp.replay is not None
        try:
            source = session_rows.resolve_prefix(inp.replay)
        except (LookupError, ValueError) as exc:
            return ToolResult.text(str(exc), is_error=True)

        updates: dict[str, object] = {}
        if inp.project is None:
            updates["project"] = source.project_id
        if inp.role is None:
            try:
                updates["role"] = EvaluateRoleEnum(source.role)
            except ValueError:
                return ToolResult.text(
                    f"source session {source.id} used unregistered role {source.role!r}; pass a role explicitly",
                    is_error=True,
                )
        if inp.model is None:
            try:
                updates["model"] = ModelEnum(source.model)
            except ValueError:
                return ToolResult.text(
                    f"source session {source.id} used unconfigured model {source.model!r}; pass --model",
                    is_error=True,
                )
        target_model = (inp.model or cast(Enum, updates["model"])).value
        if inp.effort is None and (adapted := adapt_replay_effort(source.effort, target_model, EffortEnum)):
            updates["effort"] = adapted
        if not inp.base and "app" not in inp.pins:
            app_sha = (source.repo_shas or {}).get("app")
            if not app_sha:
                return ToolResult.text(
                    f"source session {source.id} has no recorded app sha; pass --pins or --base",
                    is_error=True,
                )
            updates["pins"] = {**inp.pins, "app": app_sha}

        initial_blocks: list[PromptBlock] | None = None
        if not inp.prompt:
            opening = message_rows.first_user(source.id)
            blocks = _extract_opening_blocks(opening.content) if opening is not None else []
            if not blocks:
                return ToolResult.text(
                    f"source session {source.id} has no opening user prompt; pass a prompt explicitly",
                    is_error=True,
                )
            initial_blocks = blocks

        return inp.model_copy(update=updates), initial_blocks

    async def run_evaluate(inp: EvaluateInput, ctx: ToolContext) -> ToolResult:
        op = await run_child_op(inp, ctx)
        if op is not None:
            return op
        replaying = inp.replay is not None
        initial_blocks: list[PromptBlock] | None = None
        if replaying:
            hydrated = await asyncio.to_thread(_hydrate_replay, inp)
            if isinstance(hydrated, ToolResult):
                return hydrated
            inp, initial_blocks = hydrated
        overrides = inp.set_values()
        if inp.role_prompt is not None:
            text = _read_role_prompt(inp.role_prompt, ctx)
            if isinstance(text, ToolResult):
                return text
            overrides[ROLE_PROMPTS] = {inp.role_id: text}
        return await start_session(
            inp, ctx, child=True, conducted=True, dispatch_prompt=None, overrides=overrides,
            receiver_can_read_files=receiver_can_read_files,
            initial_blocks=initial_blocks,
            inherit_effort=not replaying,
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
            "user started. Pass `--replay <session>` to inherit a past session's opening prompt "
            "(including attachments), project, role, model, and recorded app sha; override any of "
            "them with flags (e.g. `--model`, `--pins`, `--role-prompt`). Each end of turn returns "
            "to you; answer with `evaluate --reply <child> <text>`. Gated calls and questions return "
            "the same way; answer with `evaluate --resume <request> --outcome "
            "approve|deny|escalate|mock|answer` (`mock` skips execution and returns `--result`). "
            "`evaluate --conclude <child>` ends it. Takes any registered role (e.g. reviewer); "
            "`--role-prompt FILE` replaces that role's prompt with the file's text. `--project`, "
            "`--base`, `--pins`, `--model`, `--attach`, and the App setting flags work as in `dispatch`."
        ),
        input_schema=EvaluateInput,
        argv=evaluate_argv,
        usage=(
            "evaluate [--replay <session>] [<role>] [<prompt...>] [--model M] [--effort E] [--attach PATH] [--project P] "
            "[--base B] [--pins JSON] [--role-prompt FILE] [--truncate-token-threshold=N] "
            "[--turn-compaction-floor-tokens=N] [--shape-grep-output=BOOL] | evaluate --reply <child> <text...> | "
            "evaluate --conclude <child> [--keep-branch] | evaluate --resume <request> --outcome "
            "approve|deny|escalate|mock|answer [--message TEXT] [--result TEXT [--error]]"
        ),
        approval="ALLOW",
        run=run_evaluate,
        eval_behavior=always_execute,
    )


__all__ = ["build_evaluate_tool"]
