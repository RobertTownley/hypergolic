import pytest
from pydantic import ValidationError

from hypergolic.commands import approval_bus
from hypergolic.commands.argv import parser_for
from hypergolic.contrib.tools.ask_user import (
    AskUserInput,
    Recipient,
    ask_user_tool,
    run_ask_user,
)
from hypergolic.harness.primitives.tool import ToolContext
from hypergolic.tools import approval_delegate
from hypergolic.tools.approval import ApprovalRequest, ApprovalResponse
from tests._factories import build_session


async def _noop(_event) -> None:  # pragma: no cover
    pass


@pytest.fixture
def asked():
    seen: list[ApprovalRequest] = []

    async def callback(req: ApprovalRequest) -> ApprovalResponse:
        seen.append(req)
        return ApprovalResponse(approved=True, answer="Option B")

    yield seen, callback
    approval_bus.unregister("s-top")
    approval_bus.unregister("s-child")
    approval_delegate.close("s-child")


def _ctx(session) -> ToolContext:
    return ToolContext(session=session, broadcast=_noop, tool_id="ask_user")


async def test_top_level_question_reaches_the_user_and_returns_the_answer(asked):
    seen, callback = asked
    session = build_session("s-top")
    approval_bus.register(session.id, callback, _noop)

    result = await run_ask_user(AskUserInput(question="Which?", options=["A", "B"]), _ctx(session))

    assert result.exit_code == 0 and result.stdout == "Answer from user: Option B\n"
    [req] = seen
    assert req.question == {"text": "Which?", "options": ["A", "B"]}
    assert not req.delegated


@pytest.mark.parametrize("to, child, error", [
    (None, True, "must pass --to"),
    (Recipient.USER, False, "--to is for child sessions"),
    (Recipient.PARENT, True, "isn't waiting on you"),
])
async def test_to_is_required_for_children_only(asked, to, child, error):
    _, callback = asked
    session = build_session("s-child" if child else "s-top", parent_id="p" if child else None)
    approval_bus.register(session.id, callback, _noop)

    result = await run_ask_user(AskUserInput(question="Which?", to=to), _ctx(session))

    assert result.exit_code != 0 and error in result.stderr


async def test_a_child_asking_its_parent_is_delegated(asked):
    seen, callback = asked
    session = build_session("s-child", parent_id="p")
    approval_bus.register(session.id, callback, _noop)
    approval_delegate.open_inbox(session.id, "b")

    await run_ask_user(AskUserInput(question="Which?", to=Recipient.PARENT), _ctx(session))

    assert seen[0].delegated


async def test_a_conducted_session_asks_like_a_top_level_one(asked):
    seen, callback = asked
    session = build_session("s-child", parent_id="p", conducted_by="p")
    approval_bus.register(session.id, callback, _noop)

    result = await run_ask_user(AskUserInput(question="Which?"), _ctx(session))

    assert result.exit_code == 0 and result.stdout == "Answer from user: Option B\n"
    assert seen[0].delegated and seen[0].conducted


async def test_a_conducted_session_rejects_to_like_a_top_level_one(asked):
    _, callback = asked
    session = build_session("s-child", parent_id="p", conducted_by="p")
    approval_bus.register(session.id, callback, _noop)

    result = await run_ask_user(AskUserInput(question="Which?", to=Recipient.USER), _ctx(session))

    assert result.exit_code != 0 and "--to is for child sessions" in result.stderr


async def test_no_attached_human_fails_fast():
    result = await run_ask_user(AskUserInput(question="Which?"), _ctx(build_session("s-none")))
    assert result.exit_code != 0


def test_argv_collects_options_and_joins_the_question():
    parse = parser_for(ask_user_tool.argv, AskUserInput)
    parsed = parse(["Ship", "it?", "--option", "Yes", "--option", "No", "--to", "user"])
    assert isinstance(parsed, AskUserInput)
    assert (parsed.question, parsed.options, parsed.to) == ("Ship it?", ["Yes", "No"], Recipient.USER)


def test_more_than_four_options_is_rejected():
    with pytest.raises(ValidationError):
        AskUserInput(question="q", options=["a", "b", "c", "d", "e"])
