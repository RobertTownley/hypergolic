import asyncio
from dataclasses import replace

import pytest

from hypergolic.dispatch import runner
from hypergolic.dispatch.state import (
    DispatchResult,
    _child_to_parent,
    _pending_dispatches,
    resolve_dispatch,
)
from hypergolic.tools import approval_delegate
from hypergolic.tools.approval import ApprovalRequest, ApprovalResponse

CHILD = "child-1"
PARENT = "parent-1"
BRANCH = "parent-live"


def _req(branch: str = BRANCH, repo: str = "app", tool: str = "land", rid: str = "r1") -> ApprovalRequest:
    return ApprovalRequest(
        request_id=rid, tool_name=tool, session_id=CHILD, delegated=True,
        tool_input={"arguments": {"repo": repo, "branch": branch, "sha": "a" * 40}},
    )


class Human:
    def __init__(self) -> None:
        self.asked: list[ApprovalRequest] = []

    async def __call__(self, req: ApprovalRequest) -> ApprovalResponse:
        self.asked.append(req)
        return ApprovalResponse(approved=False, denial_reason="human says no")


@pytest.fixture(autouse=True)
def _clean():
    yield
    approval_delegate.close(CHILD)
    _pending_dispatches.pop(CHILD, None)
    _child_to_parent.pop(CHILD, None)


# ── agent parent inbox ───────────────────────────────────────────


async def _pending(req: ApprovalRequest, human: Human, harness_branch: str | None = None):
    inbox = approval_delegate.open_inbox(CHILD, BRANCH, harness_branch)
    _child_to_parent[CHILD] = PARENT
    task = asyncio.ensure_future(approval_delegate.ask(req, human))
    pending = await inbox.get()
    return task, pending


async def test_parent_approves_a_merge_into_its_branch():
    task, pending = await _pending(_req(), Human())
    assert pending.parent_may_approve
    assert approval_delegate.answer("r1", PARENT, "approve", "looks good") is None
    response = await task
    assert response.approved and response.annotations[0].comment == "looks good"
    assert response.annotations[0].highlighted_text == ""  # reads like a user note, no parent label


async def test_parent_approves_a_harness_merge_into_its_harness_branch():
    task, pending = await _pending(_req(branch="parent-live-harness", repo="harness"), Human(), "parent-live-harness")
    assert pending.parent_may_approve
    assert approval_delegate.answer("r1", PARENT, "approve") is None
    assert (await task).approved


@pytest.mark.parametrize("req", [_req(branch="main"), _req(repo="harness"), _req(tool="host_cmd")])
async def test_parent_cannot_approve_anything_else(req):
    task, pending = await _pending(req, Human())
    assert not pending.parent_may_approve
    assert "only the user" in (approval_delegate.answer("r1", PARENT, "approve") or "")
    assert approval_delegate.answer("r1", PARENT, "deny", "not now") is None
    response = await task
    assert not response.approved and response.denial_reason == "not now"


async def test_escalate_asks_the_human():
    human = Human()
    task, _ = await _pending(_req(tool="host_cmd"), human)
    assert approval_delegate.answer("r1", PARENT, "escalate") is None
    assert (await task).denial_reason == "human says no"
    assert len(human.asked) == 1


async def test_mock_answers_without_running_the_call():
    human = Human()
    task, pending = await _pending(_req(tool="wiki-create-pages"), human)
    assert "mock" in approval_delegate.describe(pending)
    assert approval_delegate.answer("r1", PARENT, "mock", result='{"id": "p1"}') is None
    response = await task
    assert not response.approved and response.mock_result == '{"id": "p1"}'
    assert not response.mock_is_error and human.asked == []


async def test_mock_can_be_a_failure():
    task, _ = await _pending(_req(tool="publish"), Human())
    assert approval_delegate.answer("r1", PARENT, "mock", result="boom", result_is_error=True) is None
    assert (await task).mock_is_error


async def test_mock_needs_a_result():
    task, _ = await _pending(_req(tool="publish"), Human())
    assert "--result" in (approval_delegate.answer("r1", PARENT, "mock") or "")
    approval_delegate.close(CHILD)
    await task


async def test_a_merge_gate_cannot_be_mocked():
    task, pending = await _pending(_req(), Human())
    assert "mock" not in approval_delegate.describe(pending).split("Answer with:")[1].split("\n")[0]
    assert "cannot be mocked" in (approval_delegate.answer("r1", PARENT, "mock", result="ok") or "")
    approval_delegate.close(CHILD)
    await task


async def test_conducted_merge_gate_does_not_suggest_mock():
    conducted_land = replace(_req(), conducted=True)
    task, pending = await _pending(conducted_land, Human())
    described = approval_delegate.describe(pending)
    assert "evaluate --resume r1 --outcome approve|deny|escalate" in described
    assert "answer with mock" not in described
    approval_delegate.close(CHILD)
    await task


async def test_only_the_childs_parent_can_answer():
    task, _ = await _pending(_req(), Human())
    assert "not from one of your children" in (approval_delegate.answer("r1", "someone-else", "approve") or "")
    approval_delegate.close(CHILD)
    assert not (await task).approved


async def test_close_denies_what_still_waits():
    task, _ = await _pending(_req(), Human())
    approval_delegate.close(CHILD)
    response = await task
    assert not response.approved and response.denial_reason == approval_delegate.NO_PARENT
    assert not approval_delegate.can_delegate(CHILD)


async def test_ask_without_a_parent_is_denied():
    human = Human()
    response = await approval_delegate.ask(_req(), human)
    assert not response.approved and human.asked == []


def _question(rid: str = "q1", conducted: bool = False) -> ApprovalRequest:
    return ApprovalRequest(
        request_id=rid, tool_name="ask_user", session_id=CHILD, delegated=True, conducted=conducted,
        tool_input={}, question={"text": "Which?", "options": ["A", "B"]},
    )


async def test_parent_answers_a_question():
    task, pending = await _pending(_question(), Human())
    described = approval_delegate.describe(pending)
    assert "asking you a question" in described and "- A" in described
    assert approval_delegate.answer("q1", PARENT, "answer", "A") is None
    response = await task
    assert (response.answer, response.answered_by) == ("A", "parent")


async def test_conductor_answers_as_the_user():
    task, _ = await _pending(_question(conducted=True), Human())
    approval_delegate.answer("q1", PARENT, "answer", "B")
    assert (await task).answered_by == "user"


@pytest.mark.parametrize("outcome, message", [("approve", "x"), ("mock", "x"), ("answer", "")])
async def test_a_question_takes_only_a_non_empty_answer_or_escalate(outcome, message):
    task, _ = await _pending(_question(), Human())
    assert approval_delegate.answer("q1", PARENT, outcome, message) is not None
    approval_delegate.close(CHILD)
    await task


async def test_escalated_question_goes_to_the_human():
    human = Human()
    task, _ = await _pending(_question(), human)
    approval_delegate.answer("q1", PARENT, "escalate")
    await task
    assert [r.request_id for r in human.asked] == ["q1"]


async def test_answer_is_refused_for_an_approval():
    task, _ = await _pending(_req(), Human())
    assert "answer is for questions" in (approval_delegate.answer("r1", PARENT, "answer", "x") or "")
    approval_delegate.close(CHILD)
    await task


# ── dispatch returns early, resume waits again ───────────────────


async def test_wait_on_child_returns_for_an_approval_then_for_the_conclusion():
    loop = asyncio.get_running_loop()
    _pending_dispatches[CHILD] = loop.create_future()
    _child_to_parent[CHILD] = PARENT
    approval_delegate.open_inbox(CHILD, BRANCH)

    asking = asyncio.ensure_future(approval_delegate.ask(_req(), Human()))
    first = await runner.wait_on_child(CHILD)
    assert first.outcome == "awaiting_approval"
    assert "dispatch --resume r1" in first.conclusion
    assert CHILD in _pending_dispatches

    assert approval_delegate.answer("r1", PARENT, "approve") is None
    assert (await asyncio.wait_for(asking, 1)).approved
    resolve_dispatch(CHILD, DispatchResult(outcome="success", conclusion="done"))
    second = await runner.wait_on_child(CHILD)
    assert second.outcome == "success" and second.child_session_id == CHILD
    assert not approval_delegate.can_delegate(CHILD)


# ── relay to the conductor ───────────────────────────────────────


HELPER = "helper-1"
CONDUCTOR = "conductor-1"


@pytest.fixture
def _relay_clean():
    yield
    approval_delegate.close(HELPER)
    _child_to_parent.pop(HELPER, None)


async def test_a_helper_of_a_conducted_child_asks_the_conductor(_relay_clean):
    inbox = approval_delegate.open_inbox(CHILD, BRANCH)
    _child_to_parent[CHILD] = CONDUCTOR
    _child_to_parent[HELPER] = CHILD
    approval_delegate.open_relay(HELPER, BRANCH, CONDUCTOR, CHILD)
    assert approval_delegate.inbox_for(HELPER) is None
    assert approval_delegate.can_delegate(HELPER)

    req = replace(_req(tool="mcp", rid="r2"), session_id=HELPER)
    task = asyncio.ensure_future(approval_delegate.ask(req, Human()))
    pending = await inbox.get()
    assert pending.child_id == HELPER and approval_delegate.waiter_of("r2") == CHILD

    assert "not from one of your children" in (approval_delegate.answer("r2", CHILD, "deny") or "")
    assert approval_delegate.answer("r2", CONDUCTOR, "mock", result="[]") is None
    assert (await task).mock_result == "[]"


async def test_a_helper_with_no_live_conducted_parent_gets_no_inbox(_relay_clean):
    approval_delegate.open_relay(HELPER, BRANCH, CONDUCTOR, CHILD)
    assert not approval_delegate.can_delegate(HELPER)


async def test_a_nested_helper_relays_to_the_same_conducted_child(_relay_clean):
    approval_delegate.open_inbox(CHILD, BRANCH)
    approval_delegate.open_relay(HELPER, BRANCH, CONDUCTOR, CHILD)
    approval_delegate.open_relay("helper-2", BRANCH, CONDUCTOR, HELPER)
    try:
        assert approval_delegate.relay_target("helper-2") == CHILD
    finally:
        approval_delegate.close("helper-2")
