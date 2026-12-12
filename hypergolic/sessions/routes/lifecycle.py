import asyncio

from fastapi import APIRouter, HTTPException
from sqlalchemy.exc import NoResultFound

from hypergolic.config.settings import DEFAULT_ROLE_ID
from hypergolic.harness.app.state import get_app
from hypergolic.messages import message_rows
from hypergolic.projects.operations import project_name
from hypergolic.sessions import session_rows
from hypergolic.sessions.operations import (
    create_session,
    delete_session_tree,
    fork_session,
    update_session_effort,
)
from hypergolic.sessions.routes.listing import workflow_display
from hypergolic.sessions.schemas import (
    CreateSessionRequest,
    ForkSessionRequest,
    RoleInfo,
    SessionResponse,
    SessionSearchRequest,
    SessionSearchResponse,
    UpdateSessionRequest,
)
from hypergolic.sessions.search import search_sessions
from hypergolic.sessions.transformers import session_response
from hypergolic.sessions.usage import get_session_usage, order_by_default_and_usage
from hypergolic.skills.resolver import resolve_roles
from hypergolic.watchers import event_rows, watch_rows
from hypergolic.websocket.hub import get_hub
from hypergolic.workflows.resolver import get_session_workflow

router = APIRouter()


@router.post("", response_model=SessionResponse)
def create_session_endpoint(req: CreateSessionRequest):
    if get_app().find_project(req.project_id) is None:
        raise HTTPException(status_code=404, detail=f"Project {req.project_id!r} not found")
    if req.model is not None and get_app().find_model(req.model) is None:
        keys = ", ".join(m.key for m in get_app().models)
        raise HTTPException(
            status_code=400, detail=f"Unknown model '{req.model}'; configured models: {keys}",
        )
    try:
        session = create_session(
            project_id=req.project_id,
            base_branch=req.base_branch,
            model=req.model,
            role=req.role,
            effort=req.effort,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    session_row = session_rows.fetch_one(session.id)
    wf_state = get_session_workflow(session_row.id)
    wf_id = wf_state[0] if wf_state else None
    wf_state_id = wf_state[1] if wf_state else None
    wf_name, wf_state_name = workflow_display(wf_id, wf_state_id, {})
    return session_response(
        session_row, project_name(session_row.project_id),
        workflow_id=wf_id,
        workflow_state_id=wf_state_id,
        workflow_name=wf_name,
        workflow_state_name=wf_state_name,
    )


@router.patch("/{session_id}", response_model=SessionResponse)
async def update_session_endpoint(session_id: str, req: UpdateSessionRequest):
    try:
        if "effort" in req.model_fields_set:
            row = await asyncio.to_thread(update_session_effort, session_id, req.effort)
            await get_hub().send({
                "type": "session_effort_update",
                "role": "system",
                "session_id": session_id,
                "content": [{"effort": row.effort}],
            })
        else:
            row = await asyncio.to_thread(session_rows.fetch_one, session_id)
    except NoResultFound:
        raise HTTPException(status_code=404, detail=f"Session {session_id!r} not found") from None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    wf_state, count, active_watches, staged_events = await asyncio.gather(
        asyncio.to_thread(get_session_workflow, row.id),
        asyncio.to_thread(lambda: len(message_rows.for_session(row.id))),
        watch_rows.afor_session(row.id, statuses=("active",)),
        event_rows.afor_session(row.id, statuses=("staged",)),
    )
    wf_id = wf_state[0] if wf_state else None
    wf_state_id = wf_state[1] if wf_state else None
    wf_name, wf_state_name = await asyncio.to_thread(workflow_display, wf_id, wf_state_id, {})
    return session_response(
        row, project_name(row.project_id), count,
        workflow_id=wf_id, workflow_state_id=wf_state_id,
        workflow_name=wf_name, workflow_state_name=wf_state_name,
        active_watch_count=len(active_watches),
        staged_event_count=len(staged_events),
    )


@router.post("/{session_id}/fork", response_model=SessionResponse)
def fork_session_endpoint(session_id: str, req: ForkSessionRequest | None = None):
    try:
        forked = fork_session(session_id, with_workspace=bool(req and req.with_workspace))
    except NoResultFound:
        raise HTTPException(status_code=404, detail=f"Session {session_id!r} not found") from None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    row = session_rows.fetch_one(forked.id)
    return session_response(row, project_name(row.project_id), len(message_rows.for_session(forked.id)))


@router.get("/roles", response_model=list[RoleInfo])
def list_roles(project_id: str | None = None):
    app = get_app()
    usage = get_session_usage()
    ordered = order_by_default_and_usage(
        resolve_roles(),
        lambda r: r["id"],
        getattr(app, "default_role", DEFAULT_ROLE_ID),
        usage.roles,
    )
    return [
        RoleInfo(
            id=r["id"],
            name=r["name"],
            source=r["source"],
        )
        for r in ordered
    ]


@router.post("/search", response_model=SessionSearchResponse)
def search_sessions_endpoint(req: SessionSearchRequest):
    return SessionSearchResponse(matches=search_sessions(req.query, req.project_id, req.max_results))


@router.delete("/{session_id}")
def delete_session_endpoint(session_id: str):
    delete_session_tree(session_id)
    return {"status": "deleted"}
