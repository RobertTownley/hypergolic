import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import WebSocketDisconnect

from hypergolic.messages.types import BroadcastEvent
from hypergolic.websocket import router as router_mod
from hypergolic.websocket.hub import ConnectionHub
from hypergolic.websocket.router import websocket_endpoint
from hypergolic.websocket.turn_manager import PendingApproval, TurnManager

APPROVAL = {"type": "tool_approval_response", "tool_use_id": "tu-1", "approved": True}
CONCLUDE = {"type": "conclude_session", "session_id": "s-1", "rating": 5}
NEW_SESSION_CHAT = {"type": "chat", "message": "hello", "project_id": "p-1"}


@pytest.fixture(autouse=True)
def server():
    tm = TurnManager()
    with (
        patch.object(router_mod, "get_hub", return_value=ConnectionHub()),
        patch.object(router_mod, "get_turn_manager", return_value=tm),
        patch.object(router_mod, "verify_token", return_value=True),
        patch.object(router_mod, "resume_interrupted_sessions", new_callable=AsyncMock) as resume,
    ):
        yield SimpleNamespace(tm=tm, resume=resume)


def _client(*inbound):
    ws = AsyncMock()
    ws.cookies = {"h_token": "token"}
    ws.receive_json.side_effect = [*inbound, WebSocketDisconnect()]
    return ws


async def _chat(server, *messages):
    with (
        patch.object(router_mod, "cancel_child_dispatches") as cancel,
        patch.object(router_mod, "handle_connect") as connect,
    ):
        await websocket_endpoint(_client(*messages))
        await asyncio.gather(*server.tm.session_tasks.values())
    return cancel, connect


async def test_unauthorized():
    ws = _client()

    with patch.object(router_mod, "verify_token", return_value=False):
        await websocket_endpoint(ws)

    ws.close.assert_called_once_with(code=4003, reason="Unauthorized")
    ws.accept.assert_not_called()


@pytest.mark.parametrize(
    ("message", "handler"),
    [(CONCLUDE, "handle_conclude_session"), (APPROVAL, "resolve_approval_response")],
)
async def test_message_reaches_its_handler(message, handler):
    with patch.object(router_mod, handler) as handle:
        await websocket_endpoint(_client(message))

    handle.assert_called_once()


async def test_chat_cancels_child_dispatches_then_starts_the_turn(server):
    cancel, connect = await _chat(server, {"type": "chat", "message": "hello", "session_id": "s-1"})

    cancel.assert_awaited_once_with("s-1")
    connect.assert_awaited_once()


async def test_new_session_chats_get_distinct_turn_keys(server):
    cancel, _ = await _chat(server, NEW_SESSION_CHAT, NEW_SESSION_CHAT)

    first, second = (call.args[0] for call in cancel.await_args_list)
    assert first != second


async def test_connected_client_receives_broadcasts():
    ws = _client()

    async def broadcast_then_disconnect():
        await router_mod.broadcast(BroadcastEvent(type="test", role="system", content=[]))
        raise WebSocketDisconnect

    ws.receive_json.side_effect = broadcast_then_disconnect
    await websocket_endpoint(ws)

    assert "test" in [call.args[0]["type"] for call in ws.send_json.call_args_list]


async def test_disconnect_leaves_turns_running(server):
    release = asyncio.Event()
    cancel_requested = []

    async def turn(cancel_event: asyncio.Event) -> None:
        await release.wait()
        cancel_requested.append(cancel_event.is_set())

    task = server.tm.start_turn("s-live", turn)
    await websocket_endpoint(_client())
    release.set()
    await task

    assert cancel_requested == [False]


async def test_reconnect_sends_open_set_then_pending_approval_cards(server):
    payload = {"type": "tool_approval_request", "tool_use_id": "tu-9", "session_id": "s-1"}
    server.tm.pending_approvals["tu-9"] = PendingApproval(
        session_id="s-1", tool_name="t", payload=payload,
        future=asyncio.get_running_loop().create_future(), opened_at=0.0,
    )
    ws = _client()

    await websocket_endpoint(ws)

    sent = [call.args[0] for call in ws.send_json.call_args_list]
    assert sent.index({"type": "tool_approval_sync", "open": ["tu-9"]}) < sent.index(payload)


async def test_spectator_drops_inbound_and_skips_resume(server):
    ws = _client(APPROVAL)

    with (
        patch.object(router_mod, "verify_token", return_value=False),
        patch.object(router_mod, "readonly_session", return_value="s1"),
        patch.object(router_mod, "resolve_approval_response") as resolve,
    ):
        await websocket_endpoint(ws)

    ws.accept.assert_called_once()
    resolve.assert_not_called()
    server.resume.assert_not_awaited()


async def test_scoped_sender_forwards_only_its_session():
    ws = AsyncMock()
    sender = router_mod._SessionScopedSender(ws, "s1")

    await sender.send_json({"type": "tool_output_chunk", "session_id": "s1"})
    await sender.send_json({"type": "tool_output_chunk", "session_id": "s2"})
    await sender.send_json({"type": "error"})

    ws.send_json.assert_awaited_once_with({"type": "tool_output_chunk", "session_id": "s1"})
