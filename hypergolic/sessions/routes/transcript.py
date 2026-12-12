from contextlib import suppress
from pathlib import Path

from fastapi import APIRouter

from hypergolic.commands.flag_parser import GrammarError
from hypergolic.commands.registry import session_commands
from hypergolic.commands.tree import leaves
from hypergolic.db.utils import to_iso_utc
from hypergolic.git.commands import unmerged_commit_count
from hypergolic.git.container_git import SandboxRepoUnavailable
from hypergolic.harness.primitives.tool_group import ToolGroup
from hypergolic.invocations import recorder
from hypergolic.messages import message_rows
from hypergolic.messages.content_blocks import serialize_content_blocks
from hypergolic.sessions.operations import load_session
from hypergolic.sessions.schemas import ConcludePreview, MessageResponse
from hypergolic.tools.cmd import CMD_ID, CMD_NAME

router = APIRouter()


@router.get("/{session_id}/conclude-preview", response_model=ConcludePreview)
def get_conclude_preview(session_id: str):
    session = load_session(session_id)
    assert session.workspace_path, f"Session {session_id} has no workspace_path"
    wt = Path(session.workspace_path)
    if not wt.exists() or not session.workspace_branch:
        return ConcludePreview()

    try:
        unmerged = unmerged_commit_count(wt, session.base_branch, session.workspace_branch)
    except SandboxRepoUnavailable:
        return ConcludePreview()

    return ConcludePreview(
        branch_has_unmerged_commits=unmerged > 0,
        unmerged_count=unmerged,
    )


def _build_tool_display_names(session_id: str) -> dict[str, str]:
    try:
        session = load_session(session_id)
        names = {CMD_ID: CMD_NAME}
        for name, command in session_commands(session).items():
            names[name] = command.name
            if isinstance(command, ToolGroup):
                with suppress(GrammarError):
                    names.update({leaf.id: leaf.name for leaf in leaves(command).values()})
        return names
    except Exception:
        return {}


@router.get("/{session_id}/messages", response_model=list[MessageResponse])
def get_session_messages(session_id: str):
    tool_display_names = _build_tool_display_names(session_id)
    nested = recorder.nested_by_tool_use(session_id)
    return [
        MessageResponse(
            id=r.id,
            session_id=r.session_id,
            role=r.role,
            content=recorder.attach(serialize_content_blocks(r.content, tool_display_names), nested),
            model=r.model,
            stop_reason=r.stop_reason,
            usage=r.usage,
            truncated=r.truncated,
            created_at=to_iso_utc(r.created_at),
        )
        for r in message_rows.for_session(session_id)
    ]
