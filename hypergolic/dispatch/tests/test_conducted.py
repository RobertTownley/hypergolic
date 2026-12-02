"""Conducted children (`evaluate`): an end of turn returns, `reply` continues."""
import asyncio
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from anthropic.types import MessageParam
from sqlalchemy.exc import NoResultFound

from hypergolic.contrib.tools.approvals.paths import decide_read
from hypergolic.dispatch import runner
from hypergolic.dispatch import state as dispatch_state
from hypergolic.dispatch.state import (
    DispatchResult,
    _child_to_parent,
    _pending_dispatches,
    resolve_dispatch,
)
from hypergolic.enums import SessionStatus
from hypergolic.messages.conversation.retry import _output_format
from hypergolic.tools import approval_delegate
from tests._factories import build_session
from tests.helpers.blocks import first_text

CHILD = "child-c"
PARENT = "parent-c"


@pytest.fixture(autouse=True)
def _clean():
    yield
    approval_delegate.close(CHILD)
    _pending_dispatches.pop(CHILD, None)
    _child_to_parent.pop(CHILD, None)


def _child(conducted_by: str | None = PARENT, parent_id: str | None = PARENT):
    return SimpleNamespace(id=CHILD, base_branch="pin/abc", conducted_by=conducted_by, parent_id=parent_id)


def _end_turn(text: str) -> DispatchResult:
    return DispatchResult(outcome="ended_turn", conclusion="ended", auto_concluded=True, reply_text=text)


async def _reply(turn_runner, status=SessionStatus.IDLE, parent=PARENT, child=None):
    with (
        patch.object(dispatch_state, "_turn_runner", turn_runner),
        patch.object(runner, "load_session", return_value=child or _child()),
        patch.object(runner, "get_session_status", return_value=status),
        patch.object(runner, "load_conducted_by", return_value=(child or _child()).conducted_by),
    ):
        return await runner.reply_to_child(CHILD, parent, "one retry is enough")


async def test_reply_sends_the_next_user_turn_and_waits_again():
    sent: list[tuple[str, MessageParam]] = []

    def turn_runner(session_id, message):
        sent.append((session_id, message))
        asyncio.get_running_loop().call_soon(resolve_dispatch, session_id, _end_turn("which retry count?"))

    result = await _reply(turn_runner)
    assert sent[0][0] == CHILD
    assert first_text(list(sent[0][1]["content"])) == "one retry is enough"
    assert result.auto_concluded and result.conducted and result.reply_text == "which retry count?"


async def test_a_failed_turn_can_be_continued():
    sent: list[str] = []

    def turn_runner(session_id, message):
        sent.append(session_id)
        asyncio.get_running_loop().call_soon(resolve_dispatch, session_id, _end_turn("done"))

    result = await _reply(turn_runner, status=SessionStatus.ERROR)
    assert sent == [CHILD] and result.auto_concluded


async def test_a_concluded_child_takes_no_reply():
    result = await _reply(lambda *_: None, status=SessionStatus.CONCLUDED)
    assert result.outcome == "failure" and "concluded" in result.conclusion


@pytest.mark.parametrize("conducted_by,parent_id", [(PARENT, PARENT), (PARENT, None), (None, None)])
async def test_only_the_parent_or_conductor_can_reply(conducted_by, parent_id):
    result = await _reply(lambda *_: None, parent="someone-else", child=_child(conducted_by, parent_id))
    assert result.outcome == "failure" and "not a child of yours" in result.conclusion


async def test_reply_to_an_unknown_session_fails():
    with (
        patch.object(dispatch_state, "_turn_runner", lambda *_: None),
        patch.object(runner, "load_session", side_effect=NoResultFound("No session")),
    ):
        result = await runner.reply_to_child(CHILD, PARENT, "hello")
    assert result.outcome == "failure" and "does not exist" in result.conclusion


async def test_a_plain_child_that_ended_its_turn_takes_a_reply():
    def turn_runner(session_id, message):
        asyncio.get_running_loop().call_soon(resolve_dispatch, session_id, _end_turn("thanks, done"))

    result = await _reply(turn_runner, child=_child(conducted_by=None))
    assert result.outcome == "ended_turn" and not result.conducted


@pytest.mark.parametrize("parent_id,conducted_by,dispatched", [
    (None, None, False), (PARENT, None, True), (PARENT, PARENT, False), (PARENT, "grandparent", True),
])
def test_a_conducted_session_runs_as_a_user_started_one(parent_id, conducted_by, dispatched):
    session = build_session(parent_id=parent_id).model_copy(update={"conducted_by": conducted_by})
    assert session.is_dispatched() is dispatched
    with patch("hypergolic.harness.app.state.get_app") as app:
        app.return_value.get_role.return_value = SimpleNamespace(output_format=None)
        assert (_output_format("generalist", is_child=session.is_dispatched()) is not None) is dispatched
    read = decide_read(["/elsewhere/file"], session).decision
    assert read == ("DENY" if dispatched else "REQUIRE_APPROVAL")
