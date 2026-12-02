import json
import uuid
from collections.abc import Iterable, Mapping
from typing import Any

import httpx2
from anthropic import (
    APIStatusError,
    AuthenticationError,
    BadRequestError,
    InternalServerError,
    NotFoundError,
    PermissionDeniedError,
    RateLimitError,
)
from anthropic.lib.streaming._types import ParsedContentBlockStopEvent
from anthropic.types import (
    InputJSONDelta,
    Message,
    RawContentBlockDeltaEvent,
    RawContentBlockStartEvent,
    SignatureDelta,
    StopReason,
    TextBlock,
    TextDelta,
    ThinkingBlock,
    ThinkingDelta,
    ToolUseBlock,
    Usage,
)

SIGNATURE_PREFIX = "converse:"
REDACTED_PREFIX = "converse-redacted:"
CACHE_POINT = {"cachePoint": {"type": "default"}}
EMPTY_RESULT = "(no output)"

_STATUS_ERRORS: dict[int, type[APIStatusError]] = {
    400: BadRequestError,
    401: AuthenticationError,
    403: PermissionDeniedError,
    404: NotFoundError,
    429: RateLimitError,
}
_STREAM_STATUSES: dict[str, int] = {
    "throttlingException": 429,
    "validationException": 400,
    "serviceUnavailableException": 503,
    "modelTimeoutException": 408,
    "modelStreamErrorException": 424,
}
_ERROR_TYPES: dict[str, str] = {
    "throttlingexception": "rate_limit_error",
    "servicequotaexceededexception": "rate_limit_error",
    "serviceunavailableexception": "overloaded_error",
    "modeltimeoutexception": "timeout_error",
    "internalserverexception": "api_error",
    "modelstreamerrorexception": "api_error",
    "modelerrorexception": "api_error",
    "validationexception": "invalid_request_error",
    "accessdeniedexception": "permission_error",
    "resourcenotfoundexception": "not_found_error",
}
_STOP_REASONS: dict[str, StopReason] = {
    "end_turn": "end_turn",
    "tool_use": "tool_use",
    "max_tokens": "max_tokens",
    "stop_sequence": "stop_sequence",
    "model_context_window_exceeded": "model_context_window_exceeded",
    "guardrail_intervened": "refusal",
    "content_filtered": "refusal",
}
_IMAGE_FORMATS = {"image/jpeg": "jpeg", "image/png": "png", "image/gif": "gif", "image/webp": "webp"}


def _plain(block: Any) -> dict[str, Any]:
    return block if isinstance(block, dict) else block.model_dump(exclude_none=True)


def _blocks(content: Any) -> list[dict[str, Any]]:
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [_plain(b) for b in content]


def _cached(block: Mapping[str, Any], out: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [*out, CACHE_POINT] if out and block.get("cache_control") else out


def _media(kind: str, source: Mapping[str, Any]) -> dict[str, Any]:
    if source["type"] == "text":
        return {"text": source["data"]}
    if source["type"] != "base64":
        raise ValueError(f"Converse provider cannot send a {source['type']} {kind} source")
    if kind == "image" and source["media_type"] in _IMAGE_FORMATS:
        return {"image": {"format": _IMAGE_FORMATS[source["media_type"]], "source": {"bytes": source["data"]}}}
    if kind == "document" and source["media_type"] == "application/pdf":
        return {"document": {"format": "pdf", "name": f"document-{uuid.uuid4().hex[:8]}", "source": {"bytes": source["data"]}}}
    raise ValueError(f"Converse provider cannot send a {source['media_type']} {kind}")


def _part(block: Mapping[str, Any]) -> dict[str, Any] | None:
    if block["type"] == "text":
        return {"text": block["text"]} if block["text"] else None
    if block["type"] in ("image", "document"):
        return _media(block["type"], block["source"])
    raise ValueError(f"Converse provider cannot send a {block['type']} block")


def _tool_result(block: Mapping[str, Any]) -> dict[str, Any]:
    parts = [p for b in _blocks(block.get("content") or []) if (p := _part(b))]
    result: dict[str, Any] = {"toolUseId": block["tool_use_id"], "content": parts or [{"text": EMPTY_RESULT}]}
    if block.get("is_error"):
        result["status"] = "error"
    return {"toolResult": result}



def _assistant_content(block: Mapping[str, Any]) -> list[dict[str, Any]]:
    kind = block["type"]
    if kind == "thinking":
        signature = block.get("signature") or ""
        if signature.startswith(REDACTED_PREFIX):
            return [{"reasoningContent": {"redactedContent": signature.removeprefix(REDACTED_PREFIX)}}]
        if not signature.startswith(SIGNATURE_PREFIX) or not block.get("thinking"):
            return []
        text: dict[str, Any] = {"text": block["thinking"]}
        if signature != SIGNATURE_PREFIX:
            text["signature"] = signature.removeprefix(SIGNATURE_PREFIX)
        return [{"reasoningContent": {"reasoningText": text}}]
    if kind == "text":
        return [{"text": block["text"]}] if block["text"] else []
    if kind == "tool_use":
        return [{"toolUse": {"toolUseId": block["id"], "name": block["name"], "input": block["input"]}}]
    return []


def _messages(messages: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    anchor: tuple[int, int] | None = None
    cached: set[tuple[int, int]] = set()
    for message in messages:
        content: list[dict[str, Any]] = []
        out.append({"role": message["role"], "content": content})
        for block in _blocks(message["content"]):
            if message["role"] == "assistant":
                content += _assistant_content(block)
            elif block["type"] == "tool_result":
                content.append(_tool_result(block))
            elif part := _part(block):
                content.append(part)
                anchor = (len(out) - 1, len(content))
            if block.get("cache_control") and anchor:
                cached.add(anchor)
    for message_index, position in sorted(cached, reverse=True):
        out[message_index]["content"].insert(position, CACHE_POINT)
    return out


def _system(system: str | Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    if isinstance(system, str):
        return [{"text": system}] if system.strip() else []
    return [part for b in system if b.get("text") for part in _cached(b, [{"text": b["text"]}])]


def _tools(tools: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for tool in tools:
        if "input_schema" not in tool:
            continue
        spec: dict[str, Any] = {"name": tool["name"], "inputSchema": {"json": tool["input_schema"]}}
        if tool.get("description"):
            spec["description"] = tool["description"]
        out.append({"toolSpec": spec})
    return out


def request_body(
    *,
    model: str,
    max_tokens: int,
    messages: Iterable[Mapping[str, Any]],
    system: str | Iterable[Mapping[str, Any]] | None = None,
    tools: Iterable[Mapping[str, Any]] | None = None,
    thinking: Mapping[str, Any] | None = None,
    output_config: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {"messages": _messages(messages), "inferenceConfig": {"maxTokens": max_tokens}}
    if system and (system_parts := _system(system)):
        body["system"] = system_parts
    if tools and (tool_specs := _tools(tools)):
        body["toolConfig"] = {"tools": tool_specs}
    fmt = (output_config or {}).get("format")
    if fmt and fmt.get("type") == "json_schema":
        body["outputConfig"] = {"textFormat": {"type": "json_schema", "structure": {
            "jsonSchema": {"name": "response", "schema": json.dumps(fmt["schema"])},
        }}}
    return body


def _aws_type(response: httpx2.Response) -> str:
    return response.headers.get("x-amzn-errortype", "").split(":", 1)[0]


def _error_message(response: httpx2.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        return response.text
    if isinstance(payload, dict):
        return str(payload.get("message") or payload.get("Message") or response.text)
    return response.text


def aws_error(response: httpx2.Response, aws_type: str, message: str) -> APIStatusError:
    kind = _ERROR_TYPES.get(aws_type.lower(), aws_type or "api_error")
    text = f"Converse {response.status_code} {aws_type or kind}: {message}"
    body = {"type": "error", "error": {"type": kind, "message": text}}
    cls = _STATUS_ERRORS.get(response.status_code)
    if cls is None:
        cls = InternalServerError if response.status_code >= 500 else APIStatusError
    return cls(text, response=response, body=body)


def status_error(response: httpx2.Response) -> APIStatusError:
    return aws_error(response, _aws_type(response), _error_message(response))


def stream_exception(request: httpx2.Request, aws_type: str, payload: bytes) -> APIStatusError:
    try:
        message = str(json.loads(payload).get("message", ""))
    except (ValueError, AttributeError):
        message = payload.decode(errors="replace")
    response = httpx2.Response(_STREAM_STATUSES.get(aws_type, 500), request=request)
    return aws_error(response, aws_type, message)


def incomplete_error(request: httpx2.Request) -> APIStatusError:
    return aws_error(httpx2.Response(500, request=request), "incompleteStream", "stream ended before messageStop")


class Accumulator:
    def __init__(self, model: str):
        self.model = model
        self.blocks: list[dict[str, Any]] = []
        self.stop: str | None = None
        self.usage: dict[str, Any] = {}
        self._index: dict[int, int] = {}
        self._args: dict[int, str] = {}

    def feed(self, kind: str, event: Mapping[str, Any]) -> list[Any]:
        if kind == "messageStop":
            self.stop = event.get("stopReason") or "end_turn"
            return []
        if kind == "metadata":
            self.usage = event.get("usage") or {}
            return []
        position = event.get("contentBlockIndex", -1)
        if kind == "contentBlockStart":
            tool = (event.get("start") or {}).get("toolUse")
            if tool is None:
                return []
            return self._open(position, {"type": "tool_use", "id": tool["toolUseId"], "name": tool["name"], "input": {}})
        if kind == "contentBlockDelta":
            return self._delta(position, event.get("delta") or {})
        if kind == "contentBlockStop" and (index := self._index.get(position)) is not None:
            if index in self._args:
                self.blocks[index]["input"] = json.loads(self._args.pop(index) or "{}")
            return [ParsedContentBlockStopEvent(type="content_block_stop", index=index, content_block=self._block(index).model_dump())]
        return []

    def _open(self, position: int, block: dict[str, Any]) -> list[Any]:
        index = self._index[position] = len(self.blocks)
        self.blocks.append(block)
        return [RawContentBlockStartEvent(type="content_block_start", index=index, content_block=self._block(index))]

    def _delta(self, position: int, delta: Mapping[str, Any]) -> list[Any]:
        events: list[Any] = []
        if position not in self._index:
            if "text" in delta:
                events += self._open(position, {"type": "text", "text": ""})
            elif "reasoningContent" in delta:
                events += self._open(position, {"type": "thinking", "thinking": "", "signature": SIGNATURE_PREFIX})
            else:
                return []
        index = self._index[position]
        block = self.blocks[index]
        reasoning = delta.get("reasoningContent") or {}
        if "text" in delta:
            block["text"] += delta["text"]
            out: Any = TextDelta(type="text_delta", text=delta["text"])
        elif "toolUse" in delta:
            chunk = delta["toolUse"].get("input", "")
            self._args[index] = self._args.get(index, "") + chunk
            out = InputJSONDelta(type="input_json_delta", partial_json=chunk)
        elif "text" in reasoning:
            block["thinking"] += reasoning["text"]
            out = ThinkingDelta(type="thinking_delta", thinking=reasoning["text"])
        elif "signature" in reasoning:
            block["signature"] += reasoning["signature"]
            out = SignatureDelta(type="signature_delta", signature=reasoning["signature"])
        elif "redactedContent" in reasoning:
            block["redacted"] = block.get("redacted", "") + reasoning["redactedContent"]
            out = SignatureDelta(type="signature_delta", signature=reasoning["redactedContent"])
        else:
            return events
        return [*events, RawContentBlockDeltaEvent(type="content_block_delta", index=index, delta=out)]

    def _block(self, index: int) -> TextBlock | ThinkingBlock | ToolUseBlock:
        block = self.blocks[index]
        if block["type"] == "thinking":
            signature = REDACTED_PREFIX + block["redacted"] if block.get("redacted") else block["signature"]
            return ThinkingBlock(type="thinking", thinking=block["thinking"], signature=signature)
        if block["type"] == "tool_use":
            return ToolUseBlock(type="tool_use", id=block["id"], name=block["name"], input=block["input"])
        return TextBlock(type="text", text=block["text"])

    def message(self) -> Message:
        content = [self._block(i) for i in range(len(self.blocks))]
        stop = _STOP_REASONS.get(self.stop, "end_turn") if self.stop else None
        if any(b.type == "tool_use" for b in content) and stop == "end_turn":
            stop = "tool_use"
        return Message(
            id=f"converse_{uuid.uuid4().hex}",
            type="message",
            role="assistant",
            model=self.model,
            content=content,
            stop_reason=stop,
            stop_sequence=None,
            usage=Usage(
                input_tokens=self.usage.get("inputTokens", 0),
                output_tokens=self.usage.get("outputTokens", 0),
                cache_read_input_tokens=self.usage.get("cacheReadInputTokens", 0),
                cache_creation_input_tokens=self.usage.get("cacheWriteInputTokens", 0),
            ),
        )
