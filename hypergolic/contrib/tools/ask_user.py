"""`ask_user` — put a question to the user, or to a child's parent session.

The question rides the approval channel: the human gets a card in place of the
message box, and a delegated question reaches the parent's ``dispatch`` call
the way a child's approval requests do. A conducted child's questions always go
to its conductor, which plays the user.
"""
from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from hypergolic.commands import approval_bus
from hypergolic.commands.argv import positional
from hypergolic.harness.primitives.approval import always
from hypergolic.harness.primitives.eval_behavior import always_execute
from hypergolic.harness.primitives.results import CommandResult, InputSchema
from hypergolic.harness.primitives.tool import Tool, ToolContext
from hypergolic.ids import new_id
from hypergolic.schemas import REVIEW_QUESTION_ORIGIN
from hypergolic.tools import approval_delegate
from hypergolic.tools.approval import ApprovalRequest

MAX_OPTIONS = 4


class Recipient(StrEnum):
    PARENT = "parent"
    USER = "user"


class AskUserInput(InputSchema):
    question: str = Field(min_length=1, description="What to decide, with the context needed to answer it")
    options: list[str] = Field(
        default_factory=list, max_length=MAX_OPTIONS,
        description="Pre-written answers, recommended first. The user can always write their own",
    )
    to: Recipient | None = Field(
        default=None, description="Child sessions only, required: ask your parent session or the user",
    )


def _problem(inp: AskUserInput, ctx: ToolContext) -> str | None:
    if ctx.session.origin == REVIEW_QUESTION_ORIGIN:
        return "unavailable in review Q&A sessions; ask any clarifying question directly in your reply"
    dispatched = ctx.session.is_dispatched()
    if dispatched and inp.to is None:
        return "child sessions must pass --to parent or --to user"
    if not dispatched and inp.to is not None:
        return "--to is for child sessions; a top-level session always asks the user"
    if inp.to is Recipient.PARENT and not approval_delegate.can_delegate(ctx.session.id):
        return "your parent session isn't waiting on you; ask with --to user"
    return None


async def run_ask_user(inp: AskUserInput, ctx: ToolContext) -> CommandResult:
    problem = _problem(inp, ctx)
    if problem is not None:
        return CommandResult.fail(f"ask_user: {problem}")
    channel = approval_bus.channel(ctx.session.id)
    if channel is None:
        return CommandResult.fail("ask_user: nobody is attached to answer right now")
    delegated = ctx.session.conducted_by is not None or inp.to is Recipient.PARENT
    request = ApprovalRequest(
        request_id=new_id(),
        tool_name="ask_user",
        tool_input={"question": inp.question, "options": inp.options},
        session_id=ctx.session.id,
        tool_display_name="Question",
        delegated=delegated,
        conducted=ctx.session.conducted_by is not None,
        question={"text": inp.question, "options": inp.options},
    )
    response = await channel.callback(request)
    if response.answer is None:
        return CommandResult.fail(f"ask_user: no answer. {response.denial_reason or ''}".strip())
    return CommandResult(stdout=f"Answer from {response.answered_by}: {response.answer}\n")


ask_user_tool = Tool(
    id="ask_user",
    name="Ask User",
    description="Ask the user (or, from a child session, your parent) a question and wait for the answer",
    usage='ask_user <question...> [--option TEXT]... [--to parent|user]',
    guidance=(
        f"Up to {MAX_OPTIONS} `--option`s, recommended first; the user can always write their own answer.\n"
        "Child sessions must pass `--to`."
    ),
    tags=["question", "clarify", "ask", "decide", "ambiguous", "disagree", "arbitrate", "escalate"],
    input_schema=AskUserInput,
    argv=positional(joined="question", values={"to"}, multi={"option"}, remap={"option": "options"}),
    approval=always("ALLOW"),
    run=run_ask_user,
    eval_behavior=always_execute,
)
