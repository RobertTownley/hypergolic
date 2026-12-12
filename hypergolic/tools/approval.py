"""Tool approval dataclasses and helpers."""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from hypergolic.config.settings import settings
from hypergolic.harness.app.state import get_app
from hypergolic.harness.bridge import evaluate_harness_approval
from hypergolic.harness.primitives.approval import (
    MCPApprovalContext,
    ToolApprovalDecision,
)
from hypergolic.harness.primitives.tool import Tool
from hypergolic.schemas import REVIEW_QUESTION_ORIGIN, Session
from hypergolic.tools.approval_view import ResolvedView
from hypergolic.tools.approval_view_resolver import resolve_approval_view

logger = logging.getLogger(__name__)

_REQUIRE_APPROVAL = "REQUIRE_APPROVAL"
_ALLOW = "ALLOW"
_DENY = "DENY"
_DELEGATE = "DELEGATE"


@dataclass
class ApprovalRequest:
    #: Identifies this approval, not the tool call that caused it. A broker
    #: invocation has no tool_use_id — several may occur inside one — so the
    #: pending-approval map is keyed on this instead.
    request_id: str
    tool_name: str
    tool_input: dict[str, Any]
    session_id: str | None = None
    approval_view: ResolvedView | None = None
    tool_display_name: str | None = None
    #: Set when the decision was ``DELEGATE``: the callback asks the parent first.
    delegated: bool = False
    conducted: bool = False
    #: Set for an ``ask_user`` question, which the human answers rather than approves.
    question: dict[str, Any] | None = None


@dataclass
class AnnotationItem:
    highlighted_text: str
    comment: str


@dataclass
class ApprovalResponse:
    approved: bool
    denial_reason: str | None = None
    annotations: list[AnnotationItem] | None = None
    #: Set by a parent session (``dispatch --resume --outcome mock``): the call
    #: does not run, and the child gets this text as its result instead.
    mock_result: str | None = None
    mock_is_error: bool = False
    #: The reply to an ``ask_user`` question: an option's text or free text.
    answer: str | None = None
    answered_by: str = "user"


ApprovalCallback = Callable[[ApprovalRequest], Awaitable[ApprovalResponse]]


_CLI_APPROVAL_DENIAL = (
    "This tool requires human approval, but this session is driven headlessly "
    "by `hypergolic run` — approval can never be granted, so the call is "
    "denied automatically. Find another way: `/tools/index.md` lists every "
    "command you can reach and each README states its approval posture. If the "
    "task genuinely cannot be done without an approval-gated action, say so in "
    "your reply."
)

_REVIEW_QUESTION_APPROVAL_DENIAL = (
    "This tool requires human approval, which is unavailable in a merge-review "
    "Q&A session. Inspect files and run read-only or sandbox commands instead."
)

_CHILD_APPROVAL_DENIAL = (
    "This tool requires human approval, but you are a child session with no "
    "human in the loop \u2014 approval can never be granted, so the call is "
    "denied automatically. Find another way: `/tools/index.md` lists every "
    "command you can reach and each README states its approval posture, or, if the task "
    "genuinely cannot be done without an approval-gated action, run `conclude` with "
    "status `failure` and report the blocker to your parent session."
)


def resolve_approval_decision(
    tool: Tool,
    tool_input: dict[str, Any],
    session: Session,
) -> ToolApprovalDecision:
    """The tool's own policy, then the session-level downgrades."""
    return session_decision(evaluate_harness_approval(tool, tool_input, session), session)


def session_decision(decision: ToolApprovalDecision, session: Session) -> ToolApprovalDecision:
    """Turn a ``REQUIRE_APPROVAL`` into what this session can actually get.

    Every approval route (tool call, broker command, merge gate) applies this
    one function:

    - ``HYPERGOLIC_DANGEROUSLY_AUTO_APPROVE`` downgrades it to ``ALLOW``.
    - ``DELEGATE`` when a parent answers for the session (see
      :mod:`hypergolic.tools.approval_delegate`): the approval callback asks
      the parent, which may approve only a merge into the child's own base
      branch and must deny or escalate everything else.
    - ``DENY`` for a child nobody waits on, and for headless CLI sessions.

    Explicit ``DENY`` and ``ALLOW`` decisions stand.
    """
    from hypergolic.tools.approval_delegate import can_delegate

    if decision.decision != _REQUIRE_APPROVAL:
        return decision
    if settings.HYPERGOLIC_DANGEROUSLY_AUTO_APPROVE:
        return ToolApprovalDecision(decision=_ALLOW)
    if can_delegate(session.id):
        return ToolApprovalDecision(decision=_DELEGATE)
    if getattr(session, "origin", None) == REVIEW_QUESTION_ORIGIN:
        return ToolApprovalDecision(decision=_DENY, reason=_REVIEW_QUESTION_APPROVAL_DENIAL)
    if session.parent_id:
        return ToolApprovalDecision(decision=_DENY, reason=_CHILD_APPROVAL_DENIAL)
    if session.origin == "cli":
        return ToolApprovalDecision(decision=_DENY, reason=_CLI_APPROVAL_DENIAL)
    return decision


_MCP_RANK: dict[str, int] = {
    "ALLOW": 0,
    "DELEGATE": 1,
    "REQUIRE_APPROVAL": 2,
    "DENY": 3,
}


def _eval_mcp_policy(
    policy: Any,
    ctx: MCPApprovalContext,
    label: str,
) -> ToolApprovalDecision:
    try:
        return policy(ctx)
    except Exception:
        logger.warning(
            "%s raised an exception for '%s %s'; defaulting to REQUIRE_APPROVAL",
            label,
            ctx.server,
            ctx.tool,
            exc_info=True,
        )
        return ToolApprovalDecision(decision=_REQUIRE_APPROVAL)


def _stricter_mcp_decision(
    first: ToolApprovalDecision,
    second: ToolApprovalDecision,
) -> ToolApprovalDecision:
    if _MCP_RANK.get(second.decision, 2) > _MCP_RANK.get(first.decision, 2):
        return second
    return first


def resolve_mcp_policy(
    server: str,
    tool_name: str,
    tool_input: dict[str, Any],
    session: Session,
) -> ToolApprovalDecision:
    """Resolve app and project `mcp_approval_policy` for an MCP tool call."""
    try:
        app = get_app()
    except RuntimeError:
        return ToolApprovalDecision(decision=_REQUIRE_APPROVAL)

    project = app.find_project(session.project_id) if session.project_id else None
    app_policy = app.mcp_approval_policy
    project_policy = project.mcp_approval_policy if project is not None else None

    if app_policy is None and project_policy is None:
        return ToolApprovalDecision(decision=_REQUIRE_APPROVAL)

    is_project_only_server = (
        project is not None
        and server in project._mcp_servers
        and server not in app._mcp_servers
    )
    ctx = MCPApprovalContext(server=server, tool=tool_name, input=tool_input, session=session)

    if is_project_only_server:
        app_decision = _eval_mcp_policy(app_policy, ctx, "app.mcp_approval_policy") if app_policy else None
        if app_decision is not None and app_decision.decision == _DENY:
            return app_decision
        proj_decision = (
            _eval_mcp_policy(project_policy, ctx, "project.mcp_approval_policy")
            if project_policy
            else None
        )
        if app_decision is not None and app_decision.decision == "ALLOW":
            if proj_decision is not None and proj_decision.decision == _DENY:
                return proj_decision
            return app_decision
        if proj_decision is not None:
            return proj_decision
        return app_decision or ToolApprovalDecision(decision=_REQUIRE_APPROVAL)

    app_decision = (
        _eval_mcp_policy(app_policy, ctx, "app.mcp_approval_policy")
        if app_policy
        else ToolApprovalDecision(decision=_REQUIRE_APPROVAL)
    )
    if project_policy is None:
        return app_decision
    proj_decision = _eval_mcp_policy(project_policy, ctx, "project.mcp_approval_policy")
    return _stricter_mcp_decision(app_decision, proj_decision)


def build_resolved_view(
    tool: Tool, tool_input: dict[str, Any],
) -> ResolvedView | None:
    """Resolve ``tool.approval_view`` against ``tool_input``; ``None`` if unset."""
    if tool.approval_view is None:
        return None
    return resolve_approval_view(tool.approval_view, tool_input)
