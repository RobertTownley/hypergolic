import json

import httpx2
import pytest
from anthropic import (
    APIConnectionError,
    APIStatusError,
    BadRequestError,
    RateLimitError,
)

from hypergolic.gemini.client import AsyncGemini
from hypergolic.gemini.wire import (
    SIGNATURE_PREFIX,
    UNSIGNED_THOUGHT,
    Accumulator,
    request_body,
    status_error,
)
from hypergolic.messages.conversation.retry import _is_retryable_status

REQUEST = httpx2.Request("POST", "https://g/interactions")
EVENTS = [
    {"event_type": "interaction.created", "interaction": {}},
    {"event_type": "step.start", "index": 0, "step": {"type": "thought"}},
    {"event_type": "step.delta", "index": 0, "delta": {"type": "thought_summary", "content": {"type": "text", "text": "plan"}}},
    {"event_type": "step.delta", "index": 0, "delta": {"type": "thought_signature", "signature": "sig"}},
    {"event_type": "step.stop", "index": 0},
    {"event_type": "step.start", "index": 1, "step": {"type": "function_call", "id": "c1", "name": "cmd", "arguments": {}}},
    {"event_type": "step.delta", "index": 1, "delta": {"type": "arguments_delta", "arguments": '{"command":"ls"}'}},
    {"event_type": "step.stop", "index": 1},
    {"event_type": "interaction.completed", "interaction": {"status": "requires_action", "usage": {
        "total_input_tokens": 100, "total_cached_tokens": 60, "total_output_tokens": 5, "total_thought_tokens": 7,
    }}},
]


def test_request_body_translates_a_tool_turn():
    body = request_body(
        model="gemini-4-neon",
        max_tokens=100,
        system=[{"type": "text", "text": "a", "cache_control": {"type": "ephemeral"}}, {"type": "text", "text": "b"}],
        tools=[{"name": "cmd", "description": "Run", "input_schema": {"type": "object"}}],
        thinking={"type": "adaptive", "display": "summarized"},
        messages=[
            {"role": "user", "content": [
                {"type": "text", "text": "hi"},
                {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AA=="}},
            ]},
            {"role": "assistant", "content": [
                {"type": "thinking", "thinking": "plan", "signature": SIGNATURE_PREFIX + "sig"},
                {"type": "thinking", "thinking": "foreign", "signature": "claude-sig"},
                {"type": "tool_use", "id": "c1", "name": "cmd", "input": {"command": "ls"}},
            ]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "c1", "content": "boom", "is_error": True}]},
        ],
    )
    assert body["system_instruction"] == "a\n\nb"
    assert body["tools"] == [{"type": "function", "name": "cmd", "description": "Run", "parameters": {"type": "object"}}]
    assert body["generation_config"]["thinking_level"] == "high"
    assert body["input"] == [
        {"type": "user_input", "content": [{"type": "text", "text": "hi"}, {"type": "image", "mime_type": "image/png", "data": "AA=="}]},
        {"type": "thought", "signature": "sig", "summary": [{"type": "text", "text": "plan"}]},
        {"type": "function_call", "id": "c1", "name": "cmd", "arguments": {"command": "ls"}},
        {"type": "function_result", "call_id": "c1", "result": [{"type": "text", "text": "boom"}], "name": "cmd", "is_error": True},
    ]
    foreign = request_body(model="m", max_tokens=1, messages=[{"role": "assistant", "content": [
        {"type": "thinking", "thinking": "x", "signature": "claude-sig"},
        {"type": "tool_use", "id": "c2", "name": "cmd", "input": {}},
    ]}])["input"]
    assert foreign == [UNSIGNED_THOUGHT, {"type": "function_call", "id": "c2", "name": "cmd", "arguments": {}}]
    plain = request_body(model="m", max_tokens=1, messages=[{"role": "user", "content": "hi"}])
    assert plain["generation_config"]["thinking_level"] == "low"
    assert "tools" not in plain


def test_accumulator_streams_anthropic_events_and_round_trips_signatures():
    acc = Accumulator("gemini-4-neon", httpx2.Response(200, request=REQUEST))
    events = [e for raw in EVENTS for e in acc.feed(raw)]
    assert [(e.type, getattr(getattr(e, "delta", None), "type", None)) for e in events] == [
        ("content_block_start", None), ("content_block_delta", "thinking_delta"),
        ("content_block_delta", "signature_delta"), ("content_block_stop", None),
        ("content_block_start", None), ("content_block_delta", "input_json_delta"), ("content_block_stop", None),
    ]
    message = acc.message()
    assert message.stop_reason == "tool_use"
    assert message.usage.input_tokens == 40
    assert message.usage.cache_read_input_tokens == 60
    assert message.usage.output_tokens == 12
    resent = request_body(model="m", max_tokens=1, messages=[
        {"role": "assistant", "content": [b.model_dump() for b in message.content]},
    ])["input"]
    assert resent == [
        {"type": "thought", "signature": "sig", "summary": [{"type": "text", "text": "plan"}]},
        {"type": "function_call", "id": "c1", "name": "cmd", "arguments": {"command": "ls"}},
    ]


def test_errors_map_to_anthropic_errors_the_retry_loop_understands():
    limited = status_error(httpx2.Response(
        429, json={"error": {"status": "RESOURCE_EXHAUSTED", "message": "slow down"}}, request=REQUEST,
    ))
    assert isinstance(limited, RateLimitError) and "slow down" in limited.message
    assert _is_retryable_status(limited)
    acc = Accumulator("m", httpx2.Response(200, request=REQUEST))
    with pytest.raises(APIStatusError) as caught:
        acc.feed({"event_type": "error", "error": {"code": "gateway_timeout", "message": "late"}})
    assert _is_retryable_status(caught.value)


def _client(handler) -> AsyncGemini:
    return AsyncGemini(httpx2.AsyncClient(base_url="https://g/v1beta/", transport=httpx2.MockTransport(handler)))


async def test_stream_posts_an_interaction_and_yields_events():
    seen = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen["url"], seen["body"] = str(request.url), json.loads(request.content)
        return httpx2.Response(200, text="".join(f"data: {json.dumps(e)}\n\n" for e in EVENTS) + "data: [DONE]\n\n")

    async with _client(handler).messages.stream(model="gemini-4-neon", max_tokens=10, messages=[]) as stream:
        kinds = [e.type async for e in stream]
        message = await stream.get_final_message()
    assert seen["url"] == "https://g/v1beta/interactions"
    assert seen["body"]["stream"] is True and seen["body"]["store"] is False
    assert kinds.count("content_block_start") == 2
    assert message.stop_reason == "tool_use"


async def test_http_failures_raise_anthropic_errors():
    def refused(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("down", request=request)

    with pytest.raises(RateLimitError):
        await _client(lambda r: httpx2.Response(429, json={"error": {"message": "slow"}})).messages.create(
            model="m", max_tokens=1, messages=[],
        )
    sse_error = 'event: error\ndata: {"error":{"message":"bad arg","code":"invalid_request"}}\n\n'
    with pytest.raises(BadRequestError, match="invalid_request: bad arg"):
        await _client(lambda r: httpx2.Response(400, text=sse_error)).messages.create(model="m", max_tokens=1, messages=[])
    with pytest.raises(APIConnectionError):
        await _client(refused).messages.create(model="m", max_tokens=1, messages=[])
    with pytest.raises(APIStatusError, match="stream ended"):
        await _client(lambda r: httpx2.Response(200, text="")).messages.create(model="m", max_tokens=1, messages=[])


@pytest.mark.parametrize(("effort", "level"), [(None, "high"), ("low", "low"), ("medium", "medium"), ("high", "high")])
def test_request_body_maps_effort_to_thinking_level(effort, level):
    body = request_body(
        model="gemini-4-neon", max_tokens=100, messages=[{"role": "user", "content": "hi"}],
        thinking={"type": "adaptive"}, output_config={"effort": effort} if effort else None,
    )
    assert body["generation_config"]["thinking_level"] == level
