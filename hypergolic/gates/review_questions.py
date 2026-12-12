from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from hypergolic.commands import approval_bus
from hypergolic.config.models import resolve_model
from hypergolic.db.models import DBMessage
from hypergolic.db.utils import to_iso_utc
from hypergolic.dispatch import state as dispatch_state
from hypergolic.dispatch.child_end import end_child, end_children
from hypergolic.dispatch.lifecycle import cancel_child_dispatches
from hypergolic.enums import SessionStatus
from hypergolic.git.commands import run_git_command
from hypergolic.git.sandbox_repo import REPO_APP, REPO_HARNESS
from hypergolic.harness.app.state import get_app
from hypergolic.ids import new_id
from hypergolic.messages import message_rows
from hypergolic.messages.turn_compaction import compaction_lock
from hypergolic.messages.types import (
    CONVERSATION_SUMMARY_PREFIX,
    BroadcastEvent,
    BroadcastFn,
)
from hypergolic.projects.operations import project_name
from hypergolic.schemas import REVIEW_QUESTION_ORIGIN, Session
from hypergolic.sessions import session_rows
from hypergolic.sessions.description.store import save_description
from hypergolic.sessions.operations import (
    clone_session_messages,
    create_session,
    delete_session_tree,
    load_session,
)
from hypergolic.skills import activation_rows
from hypergolic.websocket.turn_manager import get_turn_manager
from hypergolic.workflows import workflow_rows

CancelTurnFn = Callable[[str], Awaitable[None]]


class ReviewQuestionNotFoundError(Exception):
    pass


class ReviewQuestionConflictError(Exception):
    pass


class ReviewThreadItem(BaseModel):
    id: str
    kind: Literal["question", "answer", "comment"]
    text: str
    created_at: str


class ReviewThreadResponse(BaseModel):
    id: str
    request_id: str
    child_session_id: str
    path: str | None = None
    line: int | None = None
    side: Literal["old", "new"] | None = None
    items: list[ReviewThreadItem]


class AskReviewQuestionRequest(BaseModel):
    request_id: str
    question: str = Field(..., min_length=1)
    path: str | None = None
    line: int | None = None
    side: Literal["old", "new"] | None = None
    diff_context: str | None = None


class FollowupReviewQuestionRequest(BaseModel):
    question: str = Field(..., min_length=1)


class AddThreadCommentRequest(BaseModel):
    text: str = Field(..., min_length=1)


@dataclass
class _CommentRecord:
    id: str
    text: str
    after_item_id: str | None
    created_at: datetime


@dataclass
class _ThreadRecord:
    id: str
    session_id: str
    request_id: str
    child_session_id: str
    base_sequence: int
    path: str | None = None
    line: int | None = None
    side: Literal["old", "new"] | None = None
    question_texts: dict[str, str] = field(default_factory=dict)
    comments: list[_CommentRecord] = field(default_factory=list)


_threads_by_request: dict[str, list[_ThreadRecord]] = {}
_threads_by_id: dict[str, _ThreadRecord] = {}
_closed_requests: dict[str, None] = {}
_MAX_CLOSED_REQUESTS = 512
_cleanup_tasks: set[asyncio.Task[list[str]]] = set()


def _mark_request_closed(request_id: str) -> None:
    _closed_requests[request_id] = None
    while len(_closed_requests) > _MAX_CLOSED_REQUESTS:
        oldest = next(iter(_closed_requests))
        _closed_requests.pop(oldest, None)


def _is_turn_active(session_id: str) -> bool:
    task = get_turn_manager().session_tasks.get(session_id)
    return task is not None and not task.done()


def _validate_open_land_approval(session_id: str, request_id: str) -> tuple[str, str, str]:
    if request_id in _closed_requests:
        raise ReviewQuestionNotFoundError("No open merge review matches this request.")
    payload = get_turn_manager().approval_payloads.get(request_id)
    if (
        payload is None
        or payload.get("session_id") != session_id
        or payload.get("tool_name") != "land"
    ):
        raise ReviewQuestionNotFoundError("No open merge review matches this request.")
    tool_input = payload.get("tool_input") or {}
    args = tool_input.get("arguments") or {}
    repo = str(args.get("repo") or tool_input.get("repo") or REPO_APP)
    candidate_sha = str(args.get("sha") or "")
    branch = str(args.get("branch") or "")
    if repo not in (REPO_APP, REPO_HARNESS) or not candidate_sha:
        raise ReviewQuestionConflictError("Merge review candidate commit is unavailable.")
    return repo, candidate_sha, branch


def _resolve_child_base(project_path: Path, preferred: str | None) -> str:
    if (project_path / ".git").exists():
        if preferred:
            found = run_git_command(
                "rev-parse", "--verify", "--quiet", f"refs/heads/{preferred}", cwd=project_path,
            )
            if found.returncode == 0:
                return preferred
        default = run_git_command(
            "rev-parse", "--verify", "--quiet", "refs/heads/main", cwd=project_path,
        )
        if default.returncode == 0:
            return "main"
        head = run_git_command("rev-parse", "--abbrev-ref", "HEAD", cwd=project_path)
        branch = head.stdout.strip()
        if head.returncode == 0 and branch and branch != "HEAD":
            return branch
    return preferred or "main"


async def _copy_session_state(
    parent_id: str,
    child_id: str,
    prompt_blocks: list[dict[str, Any]] | None,
) -> None:
    if prompt_blocks:
        await session_rows.aupdate(child_id, prompt_blocks=prompt_blocks)
    skills = await activation_rows.askill_ids(parent_id)
    for skill_id in skills:
        await activation_rows.record(child_id, skill_id, None)
    wf = await workflow_rows.aactive(parent_id)
    if wf is not None:
        await workflow_rows.start(child_id, wf[0], wf[1])


def _short_label(question: str) -> str:
    first_line = (question.strip().splitlines() or ["Question"])[0].strip()
    snippet = first_line[:44].rstrip()
    if len(first_line) > 44:
        snippet += "…"
    return f"Review Q&A: {snippet}"


def _review_context_note(branch: str, candidate_sha: str, repo: str) -> str:
    return (
        f"Merge review is open for `{branch or 'HEAD'}` "
        f"(candidate {candidate_sha[:12]} in /{repo}). "
        "This is an isolated forked Q&A session checked out at that "
        "merge candidate so you can answer the reviewer's questions, "
        "inspect files, or run checks and linters without affecting "
        "the pending merge. Do not push or land commits here."
    )


def _fork_review_child(
    parent: Session,
    *,
    repo: str,
    candidate_sha: str,
    branch: str,
    question: str,
) -> tuple[Session, int, list[dict[str, Any]] | None]:
    parent_row = session_rows.fetch_one(parent.id)
    project = get_app().find_project(parent.project_id)
    base_branch = (
        _resolve_child_base(Path(project.path), parent.base_branch)
        if project is not None
        else parent.base_branch
    )
    repo_pins = {**parent.repo_pins, repo: candidate_sha}
    child = create_session(
        project_id=parent.project_id,
        base_branch=base_branch,
        model=parent.model,
        role=parent.role,
        parent_id=parent.id,
        origin=REVIEW_QUESTION_ORIGIN,
        repo_pins=repo_pins,
        app_overrides=parent_row.app_overrides,
        effort=resolve_model(parent.model).adapt_effort(parent.effort),
    )
    try:
        save_description(child.id, _short_label(question))
        parent_messages = clone_session_messages(
            parent.id, child.id, preserve_usage=False
        )
        max_seq = max((r.sequence for r in parent_messages if r.sequence is not None), default=0)
        note = _review_context_note(branch, candidate_sha, repo)
        ack_text = "Understood — ready to answer questions about the merge candidate."
        last_live = next((r for r in reversed(parent_messages) if not r.truncated), None)
        tool_ids = (
            [
                str(b["id"])
                for b in last_live.content
                if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("id")
            ]
            if last_live is not None and last_live.role == "assistant"
            else []
        )
        if tool_ids:
            bridge_user = DBMessage(
                id=new_id(),
                session_id=child.id,
                role="user",
                sequence=max_seq + 1,
                content=[
                    {"type": "tool_result", "tool_use_id": tid, "content": note}
                    for tid in tool_ids
                ],
            )
            bridge_ack = DBMessage(
                id=new_id(),
                session_id=child.id,
                role="assistant",
                sequence=max_seq + 2,
                stop_reason="end_turn",
                content=[{"type": "text", "text": ack_text}],
            )
            message_rows.insert(bridge_user, bridge_ack)
            max_seq += 2
        elif last_live is not None and last_live.role == "user":
            bridge_ack = DBMessage(
                id=new_id(),
                session_id=child.id,
                role="assistant",
                sequence=max_seq + 1,
                stop_reason="end_turn",
                content=[{"type": "text", "text": f"{note}\n\n{ack_text}"}],
            )
            message_rows.insert(bridge_ack)
            max_seq += 1
        else:
            bridge_user = DBMessage(
                id=new_id(),
                session_id=child.id,
                role="user",
                sequence=max_seq + 1,
                content=[{"type": "text", "text": note}],
            )
            bridge_ack = DBMessage(
                id=new_id(),
                session_id=child.id,
                role="assistant",
                sequence=max_seq + 2,
                stop_reason="end_turn",
                content=[{"type": "text", "text": ack_text}],
            )
            message_rows.insert(bridge_user, bridge_ack)
            max_seq += 2
        return child, max_seq, session_rows.fetch_prompt_blocks(parent.id)
    except Exception:
        delete_session_tree(child.id)
        raise


def _thread_location(
    path: str | None,
    line: int | None,
    side: Literal["old", "new"] | None,
) -> str:
    if not path:
        return "General"
    loc = f"{path}:{line}" if line is not None else path
    if side == "old":
        loc += " (removed line)"
    return loc


def _format_initial_prompt(req: AskReviewQuestionRequest) -> str:
    question = req.question.strip()
    if not req.path:
        return f"[Merge review question]\n\n{question}"
    loc = _thread_location(req.path, req.line, req.side)
    parts = [f"[Merge review question on `{loc}`]"]
    if req.diff_context and req.diff_context.strip():
        parts.append(f"```diff\n{req.diff_context.strip()}\n```")
    parts.append(question)
    return "\n\n".join(parts)


def _insert_question_message(session_id: str, prompt_text: str) -> DBMessage:
    msg = DBMessage(
        id=new_id(),
        session_id=session_id,
        role="user",
        content=[{"type": "text", "text": prompt_text}],
    )
    message_rows.insert(msg)
    return msg


def _extract_text(content: list[Any]) -> str:
    parts = [
        str(b.get("text", "")).strip()
        for b in content
        if isinstance(b, dict) and b.get("type") == "text" and str(b.get("text", "")).strip()
    ]
    return "\n\n".join(parts)


def _is_completed_answer(
    rows: list[DBMessage],
    idx: int,
    *,
    next_q_idx: int,
    is_last_q: bool,
    session_status: str | None,
) -> bool:
    msg = rows[idx]
    if msg.role != "assistant" or msg.stop_reason != "end_turn":
        return False
    if not _extract_text(msg.content):
        return False
    if idx + 1 < len(rows):
        nxt = rows[idx + 1]
        if nxt.role == "user" and _extract_text(nxt.content).startswith(
            CONVERSATION_SUMMARY_PREFIX
        ):
            return False
    if msg.truncated and (is_last_q or not rows[next_q_idx].truncated):
        return False
    return not (
        is_last_q
        and idx == len(rows) - 1
        and session_status == SessionStatus.TRUNCATING
    )


def _build_thread_response(record: _ThreadRecord) -> ReviewThreadResponse:
    child_row = session_rows.fetch(record.child_session_id)
    session_status = child_row.status if child_row is not None else None
    rows = [
        r for r in message_rows.for_session(record.child_session_id)
        if (r.sequence or 0) > record.base_sequence
    ]
    q_indices = [idx for idx, r in enumerate(rows) if r.id in record.question_texts]
    comments = list(record.comments)
    emitted_comments: set[str] = set()
    items: list[ReviewThreadItem] = []

    def emit_item(item: ReviewThreadItem) -> None:
        items.append(item)
        flush_comments_after(item.id)

    def flush_comments_after(anchor_id: str | None) -> None:
        for c in comments:
            if c.id in emitted_comments or c.after_item_id != anchor_id:
                continue
            emitted_comments.add(c.id)
            emit_item(ReviewThreadItem(
                id=c.id,
                kind="comment",
                text=c.text,
                created_at=to_iso_utc(c.created_at),
            ))

    flush_comments_after(None)

    for pos, q_idx in enumerate(q_indices):
        q_row = rows[q_idx]
        emit_item(ReviewThreadItem(
            id=q_row.id,
            kind="question",
            text=record.question_texts[q_row.id],
            created_at=to_iso_utc(q_row.created_at),
        ))
        next_q_idx = q_indices[pos + 1] if pos + 1 < len(q_indices) else len(rows)
        is_last_q = pos + 1 == len(q_indices)

        final_idx = next(
            (
                idx
                for idx in range(next_q_idx - 1, q_idx, -1)
                if _is_completed_answer(
                    rows,
                    idx,
                    next_q_idx=next_q_idx,
                    is_last_q=is_last_q,
                    session_status=session_status,
                )
            ),
            None,
        )
        if final_idx is not None:
            final_msg = rows[final_idx]
            ans_text = _extract_text(final_msg.content)
            if ans_text:
                emit_item(ReviewThreadItem(
                    id=final_msg.id,
                    kind="answer",
                    text=ans_text,
                    created_at=to_iso_utc(final_msg.created_at),
                ))

    for c in comments:
        if c.id not in emitted_comments:
            emitted_comments.add(c.id)
            emit_item(ReviewThreadItem(
                id=c.id,
                kind="comment",
                text=c.text,
                created_at=to_iso_utc(c.created_at),
            ))
    return ReviewThreadResponse(
        id=record.id,
        request_id=record.request_id,
        child_session_id=record.child_session_id,
        path=record.path,
        line=record.line,
        side=record.side,
        items=items,
    )


def _child_session_payload(child_id: str) -> dict[str, Any]:
    from hypergolic.sessions.transformers import session_response

    row = session_rows.fetch_one(child_id)
    return session_response(row, project_name(row.project_id)).model_dump(mode="json")


def _require_turn_runner():
    runner = dispatch_state._turn_runner
    if runner is None:
        raise ReviewQuestionConflictError("Turn runner is not available.")
    return runner


async def ask_review_question(
    session_id: str,
    req: AskReviewQuestionRequest,
) -> ReviewThreadResponse:
    question = req.question.strip()
    if not question:
        raise ReviewQuestionConflictError("Question cannot be empty.")
    repo, candidate_sha, branch = _validate_open_land_approval(session_id, req.request_id)
    runner = _require_turn_runner()
    parent = await asyncio.to_thread(load_session, session_id)
    child, base_sequence, prompt_blocks = await asyncio.to_thread(
        _fork_review_child,
        parent,
        repo=repo,
        candidate_sha=candidate_sha,
        branch=branch,
        question=question,
    )
    try:
        await _copy_session_state(parent.id, child.id, prompt_blocks)
        prompt_text = _format_initial_prompt(req)
        async with compaction_lock(child.id):
            q_msg = await asyncio.to_thread(
                _insert_question_message, child.id, prompt_text
            )
        payload = await asyncio.to_thread(_child_session_payload, child.id)
        _validate_open_land_approval(session_id, req.request_id)
        record = _ThreadRecord(
            id=new_id(),
            session_id=session_id,
            request_id=req.request_id,
            child_session_id=child.id,
            base_sequence=base_sequence,
            path=req.path,
            line=req.line,
            side=req.side,
            question_texts={q_msg.id: question},
        )
        _threads_by_request.setdefault(req.request_id, []).append(record)
        _threads_by_id[record.id] = record
        runner(child.id, None)
    except Exception:
        await asyncio.to_thread(delete_session_tree, child.id)
        raise

    channel = approval_bus.channel(session_id)
    if channel is not None:
        await channel.broadcast(BroadcastEvent(
            type="dispatch_started",
            role="system",
            content=[{"child_session_id": child.id, "child_session": payload}],
            session_id=session_id,
        ))

    return await asyncio.to_thread(_build_thread_response, record)


def _get_thread(session_id: str, thread_id: str) -> _ThreadRecord:
    record = _threads_by_id.get(thread_id)
    if record is None or record.session_id != session_id:
        raise ReviewQuestionNotFoundError("Review question thread not found.")
    _validate_open_land_approval(session_id, record.request_id)
    return record


async def ask_followup_question(
    session_id: str,
    thread_id: str,
    req: FollowupReviewQuestionRequest,
) -> ReviewThreadResponse:
    question = req.question.strip()
    if not question:
        raise ReviewQuestionConflictError("Question cannot be empty.")
    record = _get_thread(session_id, thread_id)
    if _is_turn_active(record.child_session_id):
        raise ReviewQuestionConflictError("Wait for the current answer to finish before asking a follow-up.")
    runner = _require_turn_runner()
    async with compaction_lock(record.child_session_id):
        q_msg = await asyncio.to_thread(
            _insert_question_message, record.child_session_id, question
        )
    if _threads_by_id.get(thread_id) is not record:
        raise ReviewQuestionNotFoundError("Review question thread not found.")
    _validate_open_land_approval(session_id, record.request_id)
    if _is_turn_active(record.child_session_id):
        raise ReviewQuestionConflictError("Wait for the current answer to finish before asking a follow-up.")
    record.question_texts[q_msg.id] = question
    runner(record.child_session_id, None)
    return await asyncio.to_thread(_build_thread_response, record)


async def add_thread_comment(
    session_id: str,
    thread_id: str,
    req: AddThreadCommentRequest,
) -> ReviewThreadResponse:
    text = req.text.strip()
    if not text:
        raise ReviewQuestionConflictError("Comment cannot be empty.")
    record = _get_thread(session_id, thread_id)
    snapshot = await asyncio.to_thread(_build_thread_response, record)
    after_item_id = snapshot.items[-1].id if snapshot.items else None
    record.comments.append(_CommentRecord(
        id=new_id(),
        text=text,
        after_item_id=after_item_id,
        created_at=datetime.now(UTC),
    ))
    return await asyncio.to_thread(_build_thread_response, record)


async def remove_thread_comment(
    session_id: str,
    thread_id: str,
    comment_id: str,
) -> ReviewThreadResponse:
    record = _get_thread(session_id, thread_id)
    record.comments = [c for c in record.comments if c.id != comment_id]
    return await asyncio.to_thread(_build_thread_response, record)


async def list_review_threads(
    session_id: str,
    request_id: str,
) -> list[ReviewThreadResponse]:
    records = [
        r for r in _threads_by_request.get(request_id, [])
        if r.session_id == session_id
    ]
    return await asyncio.to_thread(
        lambda: [_build_thread_response(r) for r in records]
    )


def format_review_question_ledger(threads: list[ReviewThreadResponse]) -> list[str]:
    populated = [t for t in threads if t.items]
    if not populated:
        return []
    lines = ["", "Review Q&A ledger:"]
    for thread in populated:
        loc = _thread_location(thread.path, thread.line, thread.side)
        lines.append(f"--- [{loc}] (child session {thread.child_session_id}) ---")
        for item in thread.items:
            speaker = (
                "Reviewer asked" if item.kind == "question"
                else "Agent answered" if item.kind == "answer"
                else "Reviewer commented"
            )
            lines.append(f"{speaker}: {item.text}")
    return lines


async def _finish_records(
    records: list[_ThreadRecord],
    broadcast: BroadcastFn,
    cancel_turn: CancelTurnFn | None,
) -> list[str]:
    for r in records:
        await cancel_child_dispatches(r.child_session_id)
        if cancel_turn is not None:
            await cancel_turn(r.child_session_id)
    threads = await asyncio.to_thread(
        lambda: [_build_thread_response(r) for r in records]
    )
    for r in records:
        await end_children(r.child_session_id, broadcast, cancel_turn=cancel_turn)
        await end_child(r.child_session_id, broadcast)
    return format_review_question_ledger(threads)


async def finish_review_questions(
    *,
    request_id: str,
    broadcast: BroadcastFn,
    cancel_turn: CancelTurnFn | None = None,
) -> list[str]:
    _mark_request_closed(request_id)
    records = _threads_by_request.pop(request_id, [])
    for r in records:
        _threads_by_id.pop(r.id, None)
    if not records:
        return []
    task = asyncio.create_task(_finish_records(records, broadcast, cancel_turn))
    _cleanup_tasks.add(task)
    task.add_done_callback(_cleanup_tasks.discard)
    return await asyncio.shield(task)
