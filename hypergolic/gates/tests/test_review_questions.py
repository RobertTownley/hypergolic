from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from hypergolic.commands import approval_bus
from hypergolic.contrib.tools.ask_user import AskUserInput, run_ask_user
from hypergolic.contrib.tools.land import LandInput, _handle_land
from hypergolic.contrib.tools.merge_child import find_merge_candidates
from hypergolic.db.models import DBMessage
from hypergolic.dispatch import state as dispatch_state
from hypergolic.enums import SessionStatus
from hypergolic.gates.request import LandRequest
from hypergolic.gates.review_questions import (
    AskReviewQuestionRequest,
    ReviewQuestionNotFoundError,
    ask_review_question,
    finish_review_questions,
    format_review_question_ledger,
)
from hypergolic.gates.user_approval import run_user_approval
from hypergolic.git.parent_land import harness_parent, parent_of
from hypergolic.git.sandbox_integrate import RepoSlot
from hypergolic.harness.app.state import get_app
from hypergolic.harness.primitives.approval import ToolApprovalDecision
from hypergolic.harness.primitives.tool import ToolContext
from hypergolic.messages import message_rows
from hypergolic.messages.persistence import load_session_messages
from hypergolic.messages.types import CONVERSATION_SUMMARY_PREFIX, INTERRUPTED_SUFFIX
from hypergolic.schemas import REVIEW_QUESTION_ORIGIN
from hypergolic.sessions import session_rows
from hypergolic.sessions.errors import persist_error_message
from hypergolic.sessions.operations import load_session
from hypergolic.tools.approval import (
    ApprovalRequest,
    ApprovalResponse,
    session_decision,
)
from hypergolic.websocket.turn_manager import get_turn_manager
from tests.conftest import make_message, make_session

CANDIDATE_SHA = "c" * 40
BASE_SHA = "b" * 40


def _seed_paused_parent(project_id: str) -> str:
    sid = make_session(project_id=project_id, base_branch="main")
    make_message(sid, "user", "Add lands=False to read-only roles")
    make_message(
        sid,
        "assistant",
        content=[
            {"type": "text", "text": "Pushing changes now."},
            {
                "type": "tool_use",
                "id": "tu_push_1",
                "name": "cmd",
                "input": {"command": "git push origin HEAD:main", "container": "dev"},
            },
        ],
        model="claude-sonnet-4-5",
        stop_reason="tool_use",
        usage={"input_tokens": 1200, "output_tokens": 80},
    )
    return sid


def _register_open_approval(
    session_id: str,
    request_id: str = "req-1",
    repo: str = "app",
) -> None:
    get_turn_manager().approval_payloads[request_id] = {
        "type": "tool_approval_request",
        "tool_use_id": request_id,
        "tool_name": "land",
        "session_id": session_id,
        "tool_input": {
            "repo": repo,
            "arguments": {
                "repo": repo,
                "sha": CANDIDATE_SHA,
                "base_sha": BASE_SHA,
                "branch": "main",
                "message": "Disable landing for read-only roles",
            },
        },
    }


def test_ask_question_forks_child_closes_tool_use_and_preserves_parent(
    api_client, seed_project
):
    parent_id = _seed_paused_parent(seed_project)
    _register_open_approval(parent_id, "req-fork")
    started_turns: list[tuple[str, object]] = []
    prev_runner = dispatch_state._turn_runner
    dispatch_state.register_turn_runner(lambda sid, msg: started_turns.append((sid, msg)))
    try:
        res = api_client.post(
            f"/api/sessions/{parent_id}/review-questions",
            json={
                "request_id": "req-fork",
                "question": "Would the linter have an issue with this?",
                "path": "hypergolic/contrib/roles/registry.py",
                "line": 66,
                "side": "new",
                "diff_context": "+    lands=False,",
            },
        )
        assert res.status_code == 200
        body = res.json()
        child_id = body["child_session_id"]
        assert child_id != parent_id
        assert body["path"] == "hypergolic/contrib/roles/registry.py"
        assert body["line"] == 66
        assert [i["kind"] for i in body["items"]] == ["question"]
        assert body["items"][0]["text"] == "Would the linter have an issue with this?"
        assert started_turns == [(child_id, None)]

        child = load_session(child_id)
        assert child.parent_id == parent_id
        assert child.origin == REVIEW_QUESTION_ORIGIN
        assert not child.is_dispatched()
        assert child.repo_pins == {"app": CANDIDATE_SHA}

        parent_rows = message_rows.for_session(parent_id)
        assert len(parent_rows) == 2

        child_rows = message_rows.for_session(child_id)
        assert len(child_rows) == 5
        assert all(r.usage is None for r in child_rows)
        assert child_rows[2].role == "user"
        assert child_rows[2].content[0]["type"] == "tool_result"
        assert child_rows[2].content[0]["tool_use_id"] == "tu_push_1"
        assert child_rows[3].role == "assistant"
        assert child_rows[4].role == "user"
        assert "registry.py:66" in child_rows[4].content[0]["text"]

        loaded = load_session_messages(child_id)
        assert [m["role"] for m in loaded] == [
            "user",
            "assistant",
            "user",
            "assistant",
            "user",
        ]
    finally:
        dispatch_state._turn_runner = prev_runner
        get_turn_manager().approval_payloads.pop("req-fork", None)


def test_followup_and_static_comments_order_cleanly(api_client, seed_project):
    parent_id = _seed_paused_parent(seed_project)
    _register_open_approval(parent_id, "req-thread", repo="harness")
    prev_runner = dispatch_state._turn_runner
    dispatch_state.register_turn_runner(lambda sid, msg: None)
    try:
        created = api_client.post(
            f"/api/sessions/{parent_id}/review-questions",
            json={
                "request_id": "req-thread",
                "question": "Does this affect top-level sessions?",
            },
        ).json()
        thread_id = created["id"]
        child_id = created["child_session_id"]
        assert load_session(child_id).repo_pins == {"harness": CANDIDATE_SHA}

        make_message(
            child_id,
            "assistant",
            "Good catch — we should guard top-level sessions explicitly.",
            stop_reason="end_turn",
        )

        with_comment = api_client.post(
            f"/api/sessions/{parent_id}/review-questions/{thread_id}/comments",
            json={"text": "Okay yeah please change that"},
        )
        assert with_comment.status_code == 200

        followup = api_client.post(
            f"/api/sessions/{parent_id}/review-questions/{thread_id}/ask",
            json={"question": "Should we also add a test in test_builder.py?"},
        )
        assert followup.status_code == 200
        make_message(
            child_id,
            "assistant",
            "Yes, I will add a test case there.",
            stop_reason="end_turn",
        )

        listed = api_client.get(
            f"/api/sessions/{parent_id}/review-questions",
            params={"request_id": "req-thread"},
        )
        assert listed.status_code == 200
        items = listed.json()[0]["items"]
        assert [(i["kind"], i["text"]) for i in items] == [
            ("question", "Does this affect top-level sessions?"),
            ("answer", "Good catch — we should guard top-level sessions explicitly."),
            ("comment", "Okay yeah please change that"),
            ("question", "Should we also add a test in test_builder.py?"),
            ("answer", "Yes, I will add a test case there."),
        ]

        comment_id = items[2]["id"]
        after_delete = api_client.delete(
            f"/api/sessions/{parent_id}/review-questions/{thread_id}/comments/{comment_id}"
        )
        assert after_delete.status_code == 200
        assert [i["kind"] for i in after_delete.json()["items"]] == [
            "question",
            "answer",
            "question",
            "answer",
        ]
    finally:
        dispatch_state._turn_runner = prev_runner
        get_turn_manager().approval_payloads.pop("req-thread", None)


async def test_review_question_child_cannot_land_or_request_approval(seed_project):
    parent_id = make_session(project_id=seed_project, base_branch="main")
    child_id = make_session(
        project_id=seed_project,
        base_branch="main",
        parent_id=parent_id,
        origin=REVIEW_QUESTION_ORIGIN,
    )
    child = load_session(child_id)

    decision = session_decision(ToolApprovalDecision(decision="REQUIRE_APPROVAL"), child)
    assert decision.decision == "DENY"
    assert decision.reason is not None
    assert "merge-review Q&A" in decision.reason

    ctx = MagicMock(spec=ToolContext)
    ctx.session = child
    result = await _handle_land(
        LandInput(repo="app", branch="main", sha=CANDIDATE_SHA),
        ctx,
    )
    assert result.exit_code != 0
    assert "cannot land commits" in (result.stderr or "")

    ask_result = await run_ask_user(AskUserInput(question="Which branch?"), ctx)
    assert ask_result.exit_code != 0
    assert "review Q&A" in (ask_result.stderr or "")

    session_rows.update(parent_id, workspace_branch="main-parent")
    session_rows.update(
        child_id,
        status=SessionStatus.CONCLUDED.value,
        workspace_branch="main-child",
    )
    reloaded = load_session(child_id)
    assert parent_of(reloaded) is None
    assert harness_parent(reloaded) is None
    assert find_merge_candidates(parent_id) == []


async def test_ask_aborts_cleanly_if_gate_closes_mid_fork(seed_project):
    parent_id = _seed_paused_parent(seed_project)
    _register_open_approval(parent_id, "req-race")
    started_turns: list[str] = []
    prev_runner = dispatch_state._turn_runner
    dispatch_state.register_turn_runner(lambda sid, _msg: started_turns.append(sid))
    created_child_ids: list[str] = []

    async def closing_copy(pid: str, cid: str, blocks: object) -> None:
        created_child_ids.append(cid)
        get_turn_manager().approval_payloads.pop("req-race", None)
        await finish_review_questions(request_id="req-race", broadcast=AsyncMock())

    try:
        with patch(
            "hypergolic.gates.review_questions._copy_session_state",
            side_effect=closing_copy,
        ):
            with pytest.raises(ReviewQuestionNotFoundError):
                await ask_review_question(
                    parent_id,
                    AskReviewQuestionRequest(
                        request_id="req-race",
                        question="Raced with approval?",
                    ),
                )
        assert started_turns == []
        assert len(created_child_ids) == 1
        assert session_rows.find(id=created_child_ids[0]) == []
    finally:
        dispatch_state._turn_runner = prev_runner
        get_turn_manager().approval_payloads.pop("req-race", None)


def test_fork_injects_context_note_without_dangling_tool_use(api_client, seed_project):
    parent_id = make_session(project_id=seed_project, base_branch="main")
    make_message(parent_id, "user", "Ship it")
    make_message(parent_id, "assistant", "Background push started.", stop_reason="end_turn")
    _register_open_approval(parent_id, "req-notool")
    prev_runner = dispatch_state._turn_runner
    dispatch_state.register_turn_runner(lambda sid, msg: None)
    try:
        res = api_client.post(
            f"/api/sessions/{parent_id}/review-questions",
            json={"request_id": "req-notool", "question": "Any caveats?"},
        )
        assert res.status_code == 200
        child_id = res.json()["child_session_id"]
        loaded = load_session_messages(child_id)
        assert [m["role"] for m in loaded] == [
            "user",
            "assistant",
            "user",
            "assistant",
            "user",
        ]
        child_rows = message_rows.for_session(child_id)
        block = child_rows[2].content[0]
        assert isinstance(block, dict)
        assert "isolated forked Q&A session" in str(block.get("text", ""))
    finally:
        dispatch_state._turn_runner = prev_runner
        get_turn_manager().approval_payloads.pop("req-notool", None)


def test_comment_order_survives_turn_compaction_splice(api_client, seed_project):
    parent_id = _seed_paused_parent(seed_project)
    _register_open_approval(parent_id, "req-splice")
    prev_runner = dispatch_state._turn_runner
    dispatch_state.register_turn_runner(lambda sid, msg: None)
    try:
        created = api_client.post(
            f"/api/sessions/{parent_id}/review-questions",
            json={"request_id": "req-splice", "question": "Does ruff pass?"},
        ).json()
        thread_id = created["id"]
        child_id = created["child_session_id"]

        mid_tool = make_message(
            child_id,
            "assistant",
            content=[{"type": "tool_use", "id": "tu_1", "name": "cmd", "input": {}}],
            stop_reason="tool_use",
        )
        mid_res = make_message(
            child_id,
            "user",
            content=[{"type": "tool_result", "tool_use_id": "tu_1", "content": "ok"}],
        )
        ans = make_message(
            child_id,
            "assistant",
            "Ruff passes with zero warnings.",
            stop_reason="end_turn",
        )

        api_client.post(
            f"/api/sessions/{parent_id}/review-questions/{thread_id}/comments",
            json={"text": "Great, also check pytest."},
        )

        ans_row = next(r for r in message_rows.for_session(child_id) if r.id == ans)
        assert ans_row.sequence is not None
        summary = DBMessage(
            id="compacted-summary-1",
            session_id=child_id,
            role="assistant",
            sequence=ans_row.sequence,
            content=[{"type": "text", "text": "[summary]"}],
        )
        message_rows.splice(child_id, [mid_tool, mid_res], summary)

        listed = api_client.get(
            f"/api/sessions/{parent_id}/review-questions",
            params={"request_id": "req-splice"},
        ).json()
        assert [(i["kind"], i["text"]) for i in listed[0]["items"]] == [
            ("question", "Does ruff pass?"),
            ("answer", "Ruff passes with zero warnings."),
            ("comment", "Great, also check pytest."),
        ]
    finally:
        dispatch_state._turn_runner = prev_runner
        get_turn_manager().approval_payloads.pop("req-splice", None)


async def test_finish_review_questions_shielded_against_outer_cancellation(
    api_client, seed_project
):
    parent_id = _seed_paused_parent(seed_project)
    _register_open_approval(parent_id, "req-shield")
    prev_runner = dispatch_state._turn_runner
    dispatch_state.register_turn_runner(lambda sid, msg: None)
    try:
        created = api_client.post(
            f"/api/sessions/{parent_id}/review-questions",
            json={"request_id": "req-shield", "question": "Still running?"},
        ).json()
        child_id = created["child_session_id"]

        entered = asyncio.Event()
        release = asyncio.Event()

        async def slow_cancel(_sid: str) -> None:
            entered.set()
            await release.wait()

        broadcast = AsyncMock()
        with (
            patch(
                "hypergolic.gates.review_questions.cancel_child_dispatches",
                new=AsyncMock(),
            ) as mock_cancel_dispatches,
            patch(
                "hypergolic.gates.review_questions.end_children",
                new=AsyncMock(),
            ) as mock_end_children,
            patch(
                "hypergolic.gates.review_questions.end_child",
                new=AsyncMock(),
            ) as mock_end_child,
        ):
            caller = asyncio.create_task(
                finish_review_questions(
                    request_id="req-shield",
                    broadcast=broadcast,
                    cancel_turn=slow_cancel,
                )
            )
            await entered.wait()
            caller.cancel()
            with pytest.raises(asyncio.CancelledError):
                await caller
            release.set()
            await asyncio.sleep(0.05)

            mock_cancel_dispatches.assert_awaited_once_with(child_id)
            mock_end_children.assert_awaited_once_with(
                child_id, broadcast, cancel_turn=slow_cancel
            )
            mock_end_child.assert_awaited_once_with(child_id, broadcast)
    finally:
        dispatch_state._turn_runner = prev_runner
        get_turn_manager().approval_payloads.pop("req-shield", None)


async def test_user_approval_appends_ledger_and_ends_children(
    api_client, seed_project
):
    parent_id = _seed_paused_parent(seed_project)
    parent = load_session(parent_id)
    project = get_app().find_project(seed_project)
    assert project is not None
    host_repo = Path(project.path)
    slot = RepoSlot(
        repo="app",
        workdir="/app",
        host_repo=host_repo,
        base_branch="main",
        session_branch=f"main-{parent_id}",
        ref_scope=seed_project,
    )
    land_req = LandRequest(
        session=parent,
        project=project,
        slot=slot,
        base_sha=BASE_SHA,
        candidate=CANDIDATE_SHA,
        candidate_ref=f"refs/hypergolic/{seed_project}/candidate",
        message="work",
        broadcast=AsyncMock(),
    )

    prev_runner = dispatch_state._turn_runner
    dispatch_state.register_turn_runner(lambda sid, msg: None)
    spawned_children: list[str] = []

    async def fake_callback(req: ApprovalRequest) -> ApprovalResponse:
        get_turn_manager().approval_payloads[req.request_id] = {
            "type": "tool_approval_request",
            "tool_use_id": req.request_id,
            "tool_name": req.tool_name,
            "session_id": req.session_id,
            "tool_input": req.tool_input,
        }
        try:
            created = api_client.post(
                f"/api/sessions/{parent_id}/review-questions",
                json={
                    "request_id": req.request_id,
                    "question": "Why lands=False here?",
                    "path": "registry.py",
                    "line": 58,
                    "side": "new",
                },
            ).json()
            spawned_children.append(created["child_session_id"])
            make_message(
                created["child_session_id"],
                "assistant",
                "Reviewer roles should never push directly.",
                stop_reason="end_turn",
            )
            api_client.post(
                f"/api/sessions/{parent_id}/review-questions/{created['id']}/comments",
                json={"text": "Makes sense, please also update researcher."},
            )
            return ApprovalResponse(approved=False, denial_reason="Update researcher too")
        finally:
            get_turn_manager().approval_payloads.pop(req.request_id, None)

    broadcast = AsyncMock()
    approval_bus.register(parent_id, fake_callback, broadcast)
    try:
        with (
            patch(
                "hypergolic.gates.review_questions.end_children", new=AsyncMock()
            ) as mock_end_children,
            patch(
                "hypergolic.gates.review_questions.end_child", new=AsyncMock()
            ) as mock_end_child,
        ):
            verdict = await run_user_approval(land_req)
    finally:
        approval_bus.unregister(parent_id)
        dispatch_state._turn_runner = prev_runner

    assert not verdict.ok
    joined = "\n".join(verdict.lines)
    assert "Review Q&A ledger:" in joined
    assert "[registry.py:58]" in joined
    assert "Reviewer asked: Why lands=False here?" in joined
    assert "Agent answered: Reviewer roles should never push directly." in joined
    assert "Reviewer commented: Makes sense, please also update researcher." in joined
    assert len(spawned_children) == 1
    mock_end_children.assert_awaited_once()
    mock_end_child.assert_awaited_once_with(spawned_children[0], broadcast)


def test_non_answer_assistant_messages_excluded_from_threads_and_ledger(
    api_client, seed_project
):
    parent_id = _seed_paused_parent(seed_project)
    _register_open_approval(parent_id, "req-non-answer")
    prev_runner = dispatch_state._turn_runner
    dispatch_state.register_turn_runner(lambda sid, msg: None)
    try:
        created = api_client.post(
            f"/api/sessions/{parent_id}/review-questions",
            json={"request_id": "req-non-answer", "question": "Q1: Does this error?"},
        ).json()
        thread_id = created["id"]
        child_id = created["child_session_id"]

        persist_error_message(child_id, "AI provider error (HTTP 500): overloaded")

        listed = api_client.get(
            f"/api/sessions/{parent_id}/review-questions",
            params={"request_id": "req-non-answer"},
        ).json()
        assert [(i["kind"], i["text"]) for i in listed[0]["items"]] == [
            ("question", "Q1: Does this error?"),
        ]

        api_client.post(
            f"/api/sessions/{parent_id}/review-questions/{thread_id}/ask",
            json={"question": "Q2: Interrupted tool call?"},
        )
        make_message(
            child_id,
            "assistant",
            content=[
                {"type": "text", "text": "Let me run ruff now..."},
                {"type": "tool_use", "id": "tu_int", "name": "cmd", "input": {}},
            ],
            stop_reason="tool_use",
        )
        make_message(
            child_id,
            "user",
            content=[
                {
                    "type": "tool_result",
                    "tool_use_id": "tu_int",
                    "content": "Interrupted by user",
                    "is_error": True,
                }
            ],
        )
        make_message(
            child_id,
            "assistant",
            f"Partial answer{INTERRUPTED_SUFFIX}",
            stop_reason="interrupted",
        )

        api_client.post(
            f"/api/sessions/{parent_id}/review-questions/{thread_id}/ask",
            json={"question": "Q3: Answered before later truncation?"},
        )
        make_message(
            child_id,
            "assistant",
            "Summarized Q1 and Q2.",
            stop_reason="end_turn",
        )
        message_rows.truncate(child_id)
        make_message(
            child_id,
            "user",
            f"{CONVERSATION_SUMMARY_PREFIX}\n\nSummarized Q1 and Q2.",
        )

        mid_trunc = api_client.get(
            f"/api/sessions/{parent_id}/review-questions",
            params={"request_id": "req-non-answer"},
        ).json()
        assert [(i["kind"], i["text"]) for i in mid_trunc[0]["items"]] == [
            ("question", "Q1: Does this error?"),
            ("question", "Q2: Interrupted tool call?"),
            ("question", "Q3: Answered before later truncation?"),
        ]

        make_message(
            child_id,
            "assistant",
            "Ruff passes cleanly.",
            stop_reason="end_turn",
        )

        api_client.post(
            f"/api/sessions/{parent_id}/review-questions/{thread_id}/ask",
            json={"question": "Q4: Truncated without final answer?"},
        )
        make_message(
            child_id,
            "assistant",
            "Summarized through Q3.",
            stop_reason="end_turn",
        )
        message_rows.truncate(child_id)
        make_message(
            child_id,
            "user",
            f"{CONVERSATION_SUMMARY_PREFIX}\n\nSummarized through Q3.",
        )

        final_threads = api_client.get(
            f"/api/sessions/{parent_id}/review-questions",
            params={"request_id": "req-non-answer"},
        ).json()
        assert [(i["kind"], i["text"]) for i in final_threads[0]["items"]] == [
            ("question", "Q1: Does this error?"),
            ("question", "Q2: Interrupted tool call?"),
            ("question", "Q3: Answered before later truncation?"),
            ("answer", "Ruff passes cleanly."),
            ("question", "Q4: Truncated without final answer?"),
        ]

        from hypergolic.gates.review_questions import ReviewThreadResponse

        ledger = "\n".join(
            format_review_question_ledger(
                [ReviewThreadResponse.model_validate(t) for t in final_threads]
            )
        )
        assert "AI provider error" not in ledger
        assert "Let me run ruff now" not in ledger
        assert "Partial answer" not in ledger
        assert "Summarized" not in ledger
        assert "Agent answered: Ruff passes cleanly." in ledger
    finally:
        dispatch_state._turn_runner = prev_runner
        get_turn_manager().approval_payloads.pop("req-non-answer", None)
