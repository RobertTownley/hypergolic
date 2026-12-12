"""Shared machinery for tools that start and drive child sessions.

``dispatch`` and ``evaluate`` both start sessions through :func:`start_session`
and run ``reply``, ``resume`` and ``conclude`` through :func:`run_child_op`.
"""
from __future__ import annotations

import asyncio
import logging
from enum import Enum, StrEnum
from pathlib import Path
from typing import TYPE_CHECKING, cast

from pydantic import Field

if TYPE_CHECKING:
    from anthropic.types import DocumentBlockParam, ImageBlockParam, TextBlockParam

    PromptBlock = TextBlockParam | ImageBlockParam | DocumentBlockParam

from hypergolic.attachments.processing import process_image, process_pdf
from hypergolic.contrib.tools.approvals.paths import decide_read
from hypergolic.enums import EFFORT_LEVELS, Effort
from hypergolic.harness.app.state import get_app
from hypergolic.harness.primitives.results import InputSchema, ToolResult
from hypergolic.harness.primitives.tool import ToolContext
from hypergolic.pins.app_overrides import AppOverrides, overridden_app
from hypergolic.pins.pinned_app import snapshot_app_for
from hypergolic.schemas import Session
from hypergolic.sessions.pins import resolve_pin_refs
from hypergolic.tools import approval_delegate
from hypergolic.tools.paths import resolve_path

logger = logging.getLogger(__name__)

_IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}


def _media_block(path: Path) -> PromptBlock | None:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        data = process_pdf(path.read_bytes())
        return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": data}}
    media_type = _IMAGE_TYPES.get(suffix)
    if media_type is None:
        return None
    data, media_type = process_image(path.read_bytes(), media_type)
    return cast("ImageBlockParam", {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}})


def _render_file_reference(
    raw_path: str,
    child_session: Session,
    receiver_can_read_files: bool,
) -> str | PromptBlock:
    """Load *raw_path* for inclusion in the dispatched prompt.

    Permission model:
    - If the receiver has no shell, it has no way to read files, so mark as
      missing.
    - If the path's read approval for the receiving role is not ALLOW, mark as
      missing (REQUIRE_APPROVAL and DENY both count as "not allowed
      without user intervention").
    - Otherwise inline the file contents, or return an image or PDF as its own block.
    """
    if not receiver_can_read_files:
        return (
            f"=== {raw_path} ===\n"
            f"[not provided: receiving role cannot read files]"
        )

    decision = decide_read([raw_path], child_session)
    if decision.decision != "ALLOW":
        return (
            f"=== {raw_path} ===\n"
            f"[not provided: receiving role is not permitted to read this path]"
        )

    path = resolve_path(raw_path, child_session)
    if not path.exists():
        return f"=== {raw_path} ===\n[not provided: file not found]"
    if not path.is_file():
        return f"=== {raw_path} ===\n[not provided: not a file]"
    try:
        block = _media_block(path)
        if block is not None:
            return block
        content = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return f"=== {raw_path} ===\n[not provided: file is not valid UTF-8 text]"
    except PermissionError:
        return f"=== {raw_path} ===\n[not provided: permission denied]"
    except Exception as e:
        return f"=== {raw_path} ===\n[not provided: {e}]"
    return f"=== {raw_path} ===\n{content}"


def _build_child_session_view(parent_session: Session, role: str) -> Session:
    """Build a Session mirroring what the child will see.

    Used only for permission evaluation — no DB row is created here.
    """
    return parent_session.model_copy(
        update={"id": f"{parent_session.id}:dispatch-probe", "role": role},
    )


def _attach_references(
    prompt: str | None,
    refs: list[str],
    child_view: Session,
    can_read: bool,
    *,
    initial_blocks: list[PromptBlock] | None = None,
) -> list[PromptBlock]:
    rendered = [_render_file_reference(r, child_view, can_read) for r in refs]
    blocks: list[PromptBlock] = [r for r in rendered if not isinstance(r, str)]
    if initial_blocks is not None:
        blocks.extend(initial_blocks)
    elif prompt is not None:
        blocks.append({"type": "text", "text": prompt})
    texts = [r for r in rendered if isinstance(r, str)]
    if texts:
        blocks.append({"type": "text", "text": "## Attached file references\n\n" + "\n\n".join(texts)})
    return blocks


def _resolve_pins(pins: dict[str, str], project_id: str) -> dict[str, str]:
    """Effective full-sha pins for *project_id*."""
    if not pins:
        return {}
    project = get_app().find_project(project_id)
    if project is None:
        raise ValueError(f"Unknown project {project_id!r}")
    return resolve_pin_refs(pins, project.id, project.path)


class ResumeOutcome(StrEnum):
    APPROVE = "approve"
    DENY = "deny"
    ESCALATE = "escalate"
    MOCK = "mock"
    ANSWER = "answer"


async def _resume(inp: StartInput, parent_id: str) -> ToolResult:
    from hypergolic.dispatch.runner import wait_on_child

    if inp.outcome is None:
        return ToolResult.text("resume needs --outcome approve|deny|escalate|mock|answer", is_error=True)
    request_id = inp.resume
    assert request_id is not None
    child_id = approval_delegate.waiter_of(request_id)
    if child_id is None:
        return ToolResult.text(f"no approval request {request_id!r} is waiting", is_error=True)
    error = approval_delegate.answer(
        request_id, parent_id, inp.outcome.value, inp.message,
        result=inp.result, result_is_error=inp.result_is_error,
    )
    if error is not None:
        return ToolResult.text(error, is_error=True)
    return _result(await wait_on_child(child_id))


async def _reply(child_id: str, message: str | None, ctx: ToolContext) -> ToolResult:
    from hypergolic.dispatch.runner import reply_to_child

    if not message:
        return ToolResult.text("reply needs the message text", is_error=True)
    return _result(await reply_to_child(child_id, ctx.session.id, message))


async def _conclude_child(child_id: str, keep_branch: bool, ctx: ToolContext) -> ToolResult:
    from hypergolic.dispatch.child_end import end_child
    from hypergolic.dispatch.state import _pending_dispatches
    from hypergolic.sessions.operations import load_session

    try:
        child = await asyncio.to_thread(load_session, child_id)
    except Exception:
        return ToolResult.text(f"{child_id} does not exist", is_error=True)
    if child.parent_id != ctx.session.id:
        return ToolResult.text(f"{child_id} is not a child of yours", is_error=True)
    if child_id in _pending_dispatches:
        return ToolResult.text(
            f"{child_id} is still running; answer its request or wait on it first", is_error=True,
        )
    await end_child(child_id, ctx.broadcast, keep_branch=keep_branch)
    kept = " Its branch survives for diff_child/merge_child." if keep_branch else ""
    return ToolResult.text(f"Concluded {child_id}.{kept}")


async def run_child_op(inp: StartInput, ctx: ToolContext) -> ToolResult | None:
    """Run the ``resume``, ``conclude`` or ``reply`` *inp* names, or None when it starts a session."""
    if inp.resume is not None:
        return await _resume(inp, ctx.session.id)
    if inp.conclude is not None:
        return await _conclude_child(inp.conclude, inp.keep_branch, ctx)
    if inp.reply is not None:
        return await _reply(inp.reply, inp.prompt, ctx)
    return None


async def _dispatch_limit_error(role_id: str, parent_id: str) -> str | None:
    from hypergolic.sessions import session_rows

    role = get_app().get_role(role_id)
    limit = role.max_dispatches_per_session if role else None
    if limit is None:
        return None
    used = len(await session_rows.afind(parent_id=parent_id, role=role_id))
    if used < limit:
        return None
    return (
        f"Too many {role_id} sessions dispatched this session (limit {limit}). "
        f"Continue without another {role_id}"
    )


def _result(result) -> ToolResult:
    if result.outcome == "awaiting_approval":
        return ToolResult.text(result.conclusion)
    child_id = result.child_session_id
    tool = approval_delegate.tool_for(result.conducted)
    if result.outcome == "ended_turn":
        body = result.conclusion or result.reply_text or ""
        if result.conducted:
            return ToolResult.text(
                f"Child session {child_id} ended its turn.\n\n{body}\n\n"
                f"Reply as the user with `{tool} --reply {child_id} <text>`, or end it with `{tool} --conclude {child_id}`."
            )
        return ToolResult.text(
            f"Child session {child_id} is awaiting your reply.\n\n{body}\n\n"
            f"Reply with `{tool} --reply {child_id} <text>`, or end it with "
            f"`{tool} --conclude {child_id} [--keep-branch]`."
        )
    if result.outcome in ("failure", "error") and result.conducted:
        return ToolResult.text(
            f"Child session failed: {result.conclusion}\n\n{child_id} is still live. Reply as the user "
            f"(for example `{tool} --reply {child_id} continue`), or end it with `{tool} --conclude {child_id}`.",
            is_error=True,
        )
    if result.outcome == "started":
        return ToolResult.text(f"Started session {result.child_session_id} on branch {result.workspace_branch}")
    if result.outcome == "success":
        return ToolResult.text(result.conclusion)
    if result.outcome == "failure":
        return ToolResult.text(f"Child session failed:\n{result.conclusion}", is_error=True)
    if result.outcome == "suppressed" and result.output is not None:
        return ToolResult.text(f"Child session suppressed its task:\n{result.conclusion}")
    if result.outcome in ("error", "interrupted"):
        return ToolResult.text(result.conclusion, is_error=True)
    return ToolResult.text(f"Child session was interrupted: {result.conclusion}", is_error=True)


class StartInput(InputSchema, AppOverrides):
    """Input that ``dispatch`` and ``evaluate`` share; each narrows ``role`` to its own enum."""

    prompt: str | None = Field(default=None, description="Required unless resuming; with reply, the message to send")
    role: Enum | None = None
    project: str | None = Field(
        default=None, description="Target project id; defaults to yours"
    )
    base: str | None = Field(
        default=None,
        description=(
            "Host branch to cut the session from and land into. Defaults: a child in your "
            "project is cut from your committed tip; any other session from the project's main"
        ),
    )
    pins: dict[str, str] = Field(
        default_factory=dict,
        description="Repo slot -> git ref: app, harness, shared. Roots that slot at the ref instead of its tip",
    )
    model: Enum | None = None
    effort: Enum | None = None
    file_references: list[str] = Field(default_factory=list)
    resume: str | None = Field(
        default=None,
        description="Approval request id a child is waiting on; answer it with outcome, then wait on the child again",
    )
    outcome: ResumeOutcome | None = Field(
        default=None,
        description="With resume: approve, deny, escalate (to the user), mock (the call does not run; the child gets `result`), or answer a child's question with `message`",
    )
    message: str = Field(default="", description="With resume: your reason or note to the child")
    reply: str | None = Field(
        default=None, description="A live child of yours paused on a non-terminal outcome: send `prompt` to it as the user",
    )
    result: str | None = Field(default=None, description="With outcome=mock: the tool result the child gets")
    result_is_error: bool = Field(default=False, description="With outcome=mock: the result is a failure")
    conclude: str | None = Field(
        default=None, description="End a live child of yours that is not currently running",
    )
    keep_branch: bool = Field(
        default=False, description="With conclude: keep the child's branch for diff_child/merge_child",
    )

    @property
    def role_id(self) -> str:
        return self.role.value if self.role is not None else "generalist"

    @property
    def model_key(self) -> str | None:
        return self.model.value if self.model is not None else None

    @property
    def effort_level(self) -> Effort | None:
        return cast(Effort, self.effort.value) if self.effort is not None else None


def effort_choices() -> dict[str, str]:
    from hypergolic.config.models import available_models

    configured = {e for m in available_models() for e in m.supported_efforts()}
    levels = [e for e in EFFORT_LEVELS if e in configured] or list(EFFORT_LEVELS)
    return {e: e for e in levels}


def effort_description(*, replayable: bool = False) -> str:
    if replayable:
        return (
            "Reasoning effort; defaults to the replayed session's effort with --replay, "
            "otherwise your session's current effort (adapted to target model)"
        )
    return "Reasoning effort; defaults to your session's current effort (adapted to target model)"


def adapt_replay_effort(
    effort_raw: str | None, model_key: str, effort_enum: type[Enum],
) -> Enum | None:
    if effort_raw is None or effort_raw not in EFFORT_LEVELS:
        return None
    spec = get_app().find_model(model_key)
    adapted = spec.adapt_effort(effort_raw) if spec is not None else None
    if adapted is None or adapted not in effort_enum._value2member_map_:
        return None
    return effort_enum(adapted)


def _effort_error(app, session_model: str, model_key: str | None, effort: Effort | None) -> str | None:
    if effort is None:
        return None
    target_key = model_key or (
        session_model if app.find_model(session_model) else app.default_model
    )
    spec = app.find_model(target_key)
    supported = spec.supported_efforts() if spec is not None else ()
    if not supported:
        return f"model '{target_key}' does not support --effort"
    if effort not in supported:
        return f"model '{target_key}' does not support --effort {effort}; supported: {', '.join(supported)}"
    return None


def model_choices() -> dict[str, str]:
    from hypergolic.config.models import available_models

    return {m.key: m.key for m in available_models()}


def model_description() -> str:
    from hypergolic.config.models import available_models

    options = "; ".join(
        f"`{m.key}` {m.label} ({m.provider.name}, "
        f"${m.pricing.input:g}/${m.pricing.output:g} per MTok in/out)"
        for m in available_models()
    )
    return f"Defaults to your model. Options: {options}"


async def start_session(
    inp: StartInput,
    ctx: ToolContext,
    *,
    child: bool,
    conducted: bool,
    dispatch_prompt: str | None,
    overrides: dict[str, object],
    receiver_can_read_files: bool,
    initial_blocks: list[PromptBlock] | None = None,
    inherit_effort: bool = True,
) -> ToolResult:
    """Start the session *inp* describes."""
    from hypergolic.dispatch.runner import dispatch

    if not child and ctx.session.conducted_by:
        return ToolResult.text(
            "a simulated session can't start a standalone session; dispatch a child", is_error=True,
        )

    if inp.base and inp.pins.get("app"):
        return ToolResult.text("base and an app pin both set the start commit; give one", is_error=True)
    limit_error = await _dispatch_limit_error(inp.role_id, ctx.session.id)
    if limit_error is not None:
        return ToolResult.text(limit_error, is_error=True)
    project_id = inp.project or ctx.session.project_id
    try:
        pins = _resolve_pins(inp.pins, project_id)
    except ValueError as exc:
        return ToolResult.text(str(exc), is_error=True)
    if not initial_blocks and not inp.prompt:
        return ToolResult.text("prompt is required", is_error=True)

    pinned_app = await asyncio.to_thread(snapshot_app_for, pins, ctx.session.id)
    if overrides:
        pinned_app = overridden_app(pinned_app or get_app(), overrides)
    effort_err = _effort_error(
        pinned_app or get_app(), ctx.session.model, inp.model_key, inp.effort_level,
    )
    if effort_err is not None:
        return ToolResult.text(effort_err, is_error=True)
    child_view = _build_child_session_view(ctx.session, inp.role_id)
    content_blocks = _attach_references(
        inp.prompt,
        inp.file_references,
        child_view,
        receiver_can_read_files,
        initial_blocks=initial_blocks,
    )

    result = await dispatch(
        parent_session_id=ctx.session.id,
        content_blocks=content_blocks,
        dispatch_prompt=dispatch_prompt,
        broadcast=ctx.broadcast,
        role=inp.role_id,
        model=inp.model_key,
        effort=inp.effort_level,
        inherit_effort=inherit_effort,
        child=child,
        project_id=project_id,
        base=inp.base,
        wait=child,
        repo_pins=pins,
        pinned_app=pinned_app,
        conducted=conducted,
        app_overrides=overrides,
        keep_live=True,
    )
    return _result(result)
