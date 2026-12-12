import binascii
import json
import struct
from collections.abc import Mapping
from typing import Any

import boto3
import httpx2
import pytest
from anthropic import (
    APIConnectionError,
    APIStatusError,
    BadRequestError,
    RateLimitError,
)
from botocore.credentials import Credentials

from hypergolic.converse.client import AsyncConverse
from hypergolic.converse.wire import (
    CACHE_POINT,
    EMPTY_RESULT,
    REDACTED_PREFIX,
    SIGNATURE_PREFIX,
    Accumulator,
    request_body,
    status_error,
    stream_exception,
)
from hypergolic.messages.conversation.retry import _is_retryable_status

REQUEST = httpx2.Request("POST", "https://bedrock-runtime.us-west-2.amazonaws.com/model/m/converse-stream")
EVENTS = [
    ("messageStart", {"role": "assistant"}),
    ("contentBlockDelta", {"contentBlockIndex": 0, "delta": {"reasoningContent": {"redactedContent": "QUJD"}}}),
    ("contentBlockStop", {"contentBlockIndex": 0}),
    ("contentBlockDelta", {"contentBlockIndex": 1, "delta": {"text": "Checking"}}),
    ("contentBlockStop", {"contentBlockIndex": 1}),
    ("contentBlockStart", {"contentBlockIndex": 2, "start": {"toolUse": {"toolUseId": "call_1", "name": "cmd"}}}),
    ("contentBlockDelta", {"contentBlockIndex": 2, "delta": {"toolUse": {"input": '{"command":'}}}),
    ("contentBlockDelta", {"contentBlockIndex": 2, "delta": {"toolUse": {"input": '"ls"}'}}}),
    ("contentBlockStop", {"contentBlockIndex": 2}),
    ("messageStop", {"stopReason": "tool_use"}),
    ("metadata", {"usage": {"inputTokens": 4, "outputTokens": 80, "cacheReadInputTokens": 1628, "cacheWriteInputTokens": 7}}),
]


def test_request_body_translates_a_tool_turn():
    body = request_body(
        model="global.amazon.ergo-1.0",
        max_tokens=100,
        system=[{"type": "text", "text": "a", "cache_control": {"type": "ephemeral"}}, {"type": "text", "text": "b"}],
        tools=[
            {"name": "cmd", "description": "Run", "input_schema": {"type": "object"}, "cache_control": {"type": "ephemeral"}},
            {"type": "web_search", "name": "ws"},
        ],
        thinking={"type": "adaptive", "display": "summarized"},
        messages=[
            {"role": "user", "content": [
                {"type": "text", "text": "hi"},
                {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AA=="}},
            ]},
            {"role": "assistant", "content": [
                {"type": "thinking", "thinking": "", "signature": REDACTED_PREFIX + "QUJD"},
                {"type": "thinking", "thinking": "plan", "signature": SIGNATURE_PREFIX + "sig"},
                {"type": "thinking", "thinking": "foreign", "signature": "claude-sig"},
                {"type": "tool_use", "id": "c1", "name": "cmd", "input": {"command": "ls"}},
            ]},
            {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "c1", "content": "boom", "is_error": True, "cache_control": {"type": "ephemeral"}},
            ]},
        ],
    )
    assert body["system"] == [{"text": "a"}, CACHE_POINT, {"text": "b"}]
    assert body["toolConfig"] == {"tools": [{"toolSpec": {"name": "cmd", "description": "Run", "inputSchema": {"json": {"type": "object"}}}}]}
    assert body["inferenceConfig"] == {"maxTokens": 100}
    assert body["messages"] == [
        {"role": "user", "content": [{"text": "hi"}, {"image": {"format": "png", "source": {"bytes": "AA=="}}}, CACHE_POINT]},
        {"role": "assistant", "content": [
            {"reasoningContent": {"redactedContent": "QUJD"}},
            {"reasoningContent": {"reasoningText": {"text": "plan", "signature": "sig"}}},
            {"toolUse": {"toolUseId": "c1", "name": "cmd", "input": {"command": "ls"}}},
        ]},
        {"role": "user", "content": [{"toolResult": {"toolUseId": "c1", "content": [{"text": "boom"}], "status": "error"}}]},
    ]
    in_place = request_body(model="m", max_tokens=1, messages=[
        {"role": "user", "content": [{"type": "text", "text": "a", "cache_control": {"type": "ephemeral"}}, {"type": "text", "text": "b"}]},
    ])
    assert in_place["messages"][0]["content"] == [{"text": "a"}, CACHE_POINT, {"text": "b"}]
    plain = request_body(model="m", max_tokens=1, system=" ", messages=[
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "c2", "content": []}]},
    ])
    assert plain["messages"][0]["content"] == [{"toolResult": {"toolUseId": "c2", "content": [{"text": EMPTY_RESULT}]}}]
    assert not {"system", "toolConfig"} & plain.keys()


def test_request_body_merges_consecutive_same_role_messages():
    body = request_body(model="m", max_tokens=1, messages=[
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "c1", "content": "ok"}]},
        {"role": "user", "content": [{"type": "text", "text": "reply"}]},
    ])
    assert [m["role"] for m in body["messages"]] == ["user"]
    assert body["messages"][0]["content"][1] == {"text": "reply"}


def test_request_body_rejects_unsendable_media():
    with pytest.raises(ValueError, match="url image"):
        request_body(model="m", max_tokens=1, messages=[
            {"role": "user", "content": [{"type": "image", "source": {"type": "url", "url": "https://x/y.png"}}]},
        ])


def test_accumulator_streams_anthropic_events_and_round_trips_reasoning():
    acc = Accumulator("global.amazon.ergo-1.0")
    events = [e for kind, raw in EVENTS for e in acc.feed(kind, raw)]
    assert [(e.type, getattr(getattr(e, "delta", None), "type", None)) for e in events] == [
        ("content_block_start", None), ("content_block_delta", "signature_delta"), ("content_block_stop", None),
        ("content_block_start", None), ("content_block_delta", "text_delta"), ("content_block_stop", None),
        ("content_block_start", None), ("content_block_delta", "input_json_delta"),
        ("content_block_delta", "input_json_delta"), ("content_block_stop", None),
    ]
    message = acc.message()
    assert message.stop_reason == "tool_use"
    assert message.usage.input_tokens == 4
    assert message.usage.output_tokens == 80
    assert message.usage.cache_read_input_tokens == 1628
    assert message.usage.cache_creation_input_tokens == 7
    resent = request_body(model="m", max_tokens=1, messages=[
        {"role": "assistant", "content": [b.model_dump() for b in message.content]},
    ])["messages"][0]["content"]
    assert resent == [
        {"reasoningContent": {"redactedContent": "QUJD"}},
        {"text": "Checking"},
        {"toolUse": {"toolUseId": "call_1", "name": "cmd", "input": {"command": "ls"}}},
    ]


def test_accumulator_reads_visible_reasoning_and_maps_stop_reasons():
    acc = Accumulator("m")
    for kind, raw in [
        ("contentBlockDelta", {"contentBlockIndex": 0, "delta": {"reasoningContent": {"text": "plan"}}}),
        ("contentBlockDelta", {"contentBlockIndex": 0, "delta": {"reasoningContent": {"signature": "sig"}}}),
        ("contentBlockStop", {"contentBlockIndex": 0}),
        ("messageStop", {"stopReason": "guardrail_intervened"}),
    ]:
        acc.feed(kind, raw)
    message = acc.message()
    assert message.content[0].model_dump() == {"type": "thinking", "thinking": "plan", "signature": SIGNATURE_PREFIX + "sig"}
    assert message.stop_reason == "refusal"


def test_errors_map_to_anthropic_errors_the_retry_loop_understands():
    limited = status_error(httpx2.Response(
        429, json={"message": "slow down"}, headers={"x-amzn-ErrorType": "ThrottlingException:http://internal"}, request=REQUEST,
    ))
    assert isinstance(limited, RateLimitError) and "slow down" in limited.message
    assert _is_retryable_status(limited)
    invalid = status_error(httpx2.Response(
        400, json={"message": "bad"}, headers={"x-amzn-ErrorType": "ValidationException"}, request=REQUEST,
    ))
    assert isinstance(invalid, BadRequestError) and not _is_retryable_status(invalid)
    for kind in ("modelStreamErrorException", "throttlingException", "modelTimeoutException"):
        assert _is_retryable_status(stream_exception(REQUEST, kind, b'{"message":"late"}'))
    assert not _is_retryable_status(stream_exception(REQUEST, "validationException", b'{"message":"no"}'))


def _frame(headers: dict[str, str], payload: bytes) -> bytes:
    encoded = b"".join(
        struct.pack("!B", len(k)) + k.encode() + struct.pack("!BH", 7, len(v)) + v.encode() for k, v in headers.items()
    )
    total = 16 + len(encoded) + len(payload)
    prelude = struct.pack("!II", total, len(encoded))
    head = prelude + struct.pack("!I", binascii.crc32(prelude)) + encoded + payload
    return head + struct.pack("!I", binascii.crc32(head))


def _event(kind: str, payload: Mapping[str, Any]) -> bytes:
    return _frame({":message-type": "event", ":event-type": kind, ":content-type": "application/json"}, json.dumps(payload).encode())


def _client(handler) -> AsyncConverse:
    session = boto3.Session(aws_access_key_id="AKID", aws_secret_access_key="secret", region_name="us-west-2")
    assert isinstance(session.get_credentials(), Credentials)
    http = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
    return AsyncConverse(http, session, "us-west-2", {"x-team": "platform"})


async def test_stream_signs_a_converse_request_and_yields_events():
    seen = {}

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen["request"] = request
        return httpx2.Response(200, content=b"".join(_event(k, e) for k, e in EVENTS))

    client = _client(handler)
    async with client.messages.stream(model="arn:aws:bedrock:us-west-2:1:inference-profile/x", max_tokens=10, messages=[]) as stream:
        kinds = [e.type async for e in stream]
        message = await stream.get_final_message()
    request = seen["request"]
    assert request.url.raw_path == b"/model/arn%3Aaws%3Abedrock%3Aus-west-2%3A1%3Ainference-profile%2Fx/converse-stream"
    assert request.headers["authorization"].startswith("AWS4-HMAC-SHA256 Credential=AKID/")
    assert "x-team" in request.headers["authorization"] and request.headers["x-team"] == "platform"
    assert json.loads(request.content)["inferenceConfig"] == {"maxTokens": 10}
    assert kinds.count("content_block_start") == 3
    assert message.stop_reason == "tool_use"


async def test_stream_failures_raise_anthropic_errors():
    def exception_frame(request: httpx2.Request) -> httpx2.Response:
        frame = _frame({":message-type": "exception", ":exception-type": "throttlingException"}, b'{"message":"busy"}')
        return httpx2.Response(200, content=_event("messageStart", {"role": "assistant"}) + frame)

    with pytest.raises(APIStatusError, match="busy"):
        async with _client(exception_frame).messages.stream(model="m", max_tokens=1, messages=[]) as stream:
            [e async for e in stream]

    def truncated(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, content=_event("messageStart", {"role": "assistant"}))

    with pytest.raises(APIStatusError, match="incompleteStream"):
        await _client(truncated).messages.create(model="m", max_tokens=1, messages=[])

    def refused(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("down", request=request)

    with pytest.raises(APIConnectionError):
        await _client(refused).messages.create(model="m", max_tokens=1, messages=[])

    def denied(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(403, json={"message": "nope"}, headers={"x-amzn-ErrorType": "AccessDeniedException"})

    with pytest.raises(APIStatusError, match="nope"):
        await _client(denied).messages.create(model="m", max_tokens=1, messages=[])


def test_request_body_accepts_output_config():
    body = request_body(model="m", max_tokens=1, messages=[{"role": "user", "content": "hi"}], output_config={"effort": "low"})
    assert "output_config" not in body
