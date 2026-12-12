from fastapi import APIRouter, HTTPException, Query

from hypergolic.gates.review_questions import (
    AddThreadCommentRequest,
    AskReviewQuestionRequest,
    FollowupReviewQuestionRequest,
    ReviewQuestionConflictError,
    ReviewQuestionNotFoundError,
    ReviewThreadResponse,
    add_thread_comment,
    ask_followup_question,
    ask_review_question,
    list_review_threads,
    remove_thread_comment,
)

router = APIRouter()


@router.get("/{session_id}/review-questions", response_model=list[ReviewThreadResponse])
async def get_review_questions_endpoint(
    session_id: str,
    request_id: str = Query(..., min_length=1),
):
    return await list_review_threads(session_id, request_id)


@router.post("/{session_id}/review-questions", response_model=ReviewThreadResponse)
async def ask_review_question_endpoint(
    session_id: str,
    req: AskReviewQuestionRequest,
):
    try:
        return await ask_review_question(session_id, req)
    except ReviewQuestionNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ReviewQuestionConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post(
    "/{session_id}/review-questions/{thread_id}/ask",
    response_model=ReviewThreadResponse,
)
async def ask_followup_question_endpoint(
    session_id: str,
    thread_id: str,
    req: FollowupReviewQuestionRequest,
):
    try:
        return await ask_followup_question(session_id, thread_id, req)
    except ReviewQuestionNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ReviewQuestionConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post(
    "/{session_id}/review-questions/{thread_id}/comments",
    response_model=ReviewThreadResponse,
)
async def add_thread_comment_endpoint(
    session_id: str,
    thread_id: str,
    req: AddThreadCommentRequest,
):
    try:
        return await add_thread_comment(session_id, thread_id, req)
    except ReviewQuestionNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ReviewQuestionConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.delete(
    "/{session_id}/review-questions/{thread_id}/comments/{comment_id}",
    response_model=ReviewThreadResponse,
)
async def remove_thread_comment_endpoint(
    session_id: str,
    thread_id: str,
    comment_id: str,
):
    try:
        return await remove_thread_comment(session_id, thread_id, comment_id)
    except ReviewQuestionNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
