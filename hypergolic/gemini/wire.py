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

SIGNATURE_PREFIX = "gemini:"
UNSIGNED_THOUGHT = {"type": "thought", "signature": "skip_thought_signature_validator"}

_STATUS_ERRORS: dict[int, type[APIStatusError]] = {
    400: BadRequestError,
    401: AuthenticationError,
    403: PermissionDeniedError,
    404: NotFoundError,
    429: RateLimitError,
}
_STOP_REASONS: dict[str, StopReason] = {"incomplete": "max_tokens", "budget_exceeded": "max_tokens"}


def _plain(block: Any) -> dict[str, Any]:
    return block if isinstance(block, dict) else block.model_dump(exclude_none=True)


def _blocks(content: Any) -> list[dict[str, Any]]:
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [_plain(b) for b in content]


def _media(kind: str, source: Mapping[str, Any]) -> dict[str, Any]:
    if source["type"] == "base64":
        return {"type": kind, "mime_type": source["media_type"], "data": source["data"]}
    if source["type"] == "url":
        return {"type": kind, "uri": source["url"]}
    if source["type"] == "text":
        return {"type": "text", "text": source["data"]}
    raise ValueError(f"Gemini provider cannot send a {source['type']} {kind} source")


def _part(block: Mapping[str, Any]) -> dict[str, Any] | None:
    if block["type"] == "text":
        return {"type": "text", "text": block["text"]} if block["text"] else None
    if block["type"] in ("image", "document"):
        return _media(block["type"], block["source"])
    raise ValueError(f"Gemini provider cannot send a {block['type']} block")


def _function_result(block: Mapping[str, Any], names: Mapping[str, str]) -> dict[str, Any]:
    step: dict[str, Any] = {
        "type": "function_result",
        "call_id": block["tool_use_id"],
        "result": [p for b in _blocks(block.get("content") or []) if (p := _part(b))] or [{"type": "text", "text": ""}],
    }
    if name := names.get(block["tool_use_id"]):
        step["name"] = name
    if block.get("is_error"):
        step["is_error"] = True
    return step


def _model_step(block: Mapping[str, Any], names: dict[str, str]) -> dict[str, Any] | None:
    kind = block["type"]
    if kind == "thinking":
        signature = block.get("signature") or ""
        if not signature.startswith(SIGNATURE_PREFIX) or signature == SIGNATURE_PREFIX:
            return None
        step: dict[str, Any] = {"type": "thought", "signature": signature.removeprefix(SIGNATURE_PREFIX)}
        if block.get("thinking"):
            step["summary"] = [{"type": "text", "text": block["thinking"]}]
        return step
    if kind == "text":
        return {"type": "model_output", "content": [{"type": "text", "text": block["text"]}]} if block["text"] else None
    if kind == "tool_use":
        names[block["id"]] = block["name"]
        return {"type": "function_call", "id": block["id"], "name": block["name"], "arguments": block["input"]}
    return None


def _steps(messages: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    names: dict[str, str] = {}
    steps: list[dict[str, Any]] = []
    for message in messages:
        blocks = _blocks(message["content"])
        if message["role"] == "assistant":
            turn = [s for b in blocks if (s := _model_step(b, names))]
            calls = [i for i, s in enumerate(turn) if s["type"] == "function_call"]
            if calls and not any(s["type"] == "thought" for s in turn[:calls[0]]):
                turn.insert(calls[0], UNSIGNED_THOUGHT)
            steps += turn
            continue
        parts = []
        for block in blocks:
            if block["type"] == "tool_result":
                steps.append(_function_result(block, names))
            elif part := _part(block):
                parts.append(part)
        if parts:
            steps.append({"type": "user_input", "content": parts})
    return steps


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
    thinks = thinking is not None and thinking.get("type") != "disabled"
    body: dict[str, Any] = {
        "model": model,
        "input": _steps(messages),
        "store": False,
        "stream": True,
        "generation_config": {
            "max_output_tokens": max_tokens,
            "thinking_level": "high" if thinks else "low",
            "thinking_summaries": "auto",
        },
    }
    if system:
        body["system_instruction"] = system if isinstance(system, str) else "\n\n".join(b["text"] for b in system)
    if tools:
        body["tools"] = [
            {"type": "function", "name": t["name"], "description": t.get("description", ""), "parameters": t["input_schema"]}
            for t in tools if "input_schema" in t
        ]
    fmt = (output_config or {}).get("format")
    if fmt and fmt.get("type") == "json_schema":
        body["response_format"] = {"type": "text", "mime_type": "application/json", "schema": fmt["schema"]}
    return body


def _error_payload(text: str) -> Mapping[str, Any]:
    for chunk in (text, *(line[5:] for line in text.splitlines() if line.startswith("data:"))):
        try:
            error = json.loads(chunk).get("error")
        except (ValueError, AttributeError):
            continue
        if isinstance(error, dict):
            return error
    return {}


def status_error(response: httpx2.Response) -> APIStatusError:
    error = _error_payload(response.text)
    kind = str(error.get("status") or error.get("code") or "api_error").lower()
    message = f"Gemini {response.status_code} {kind}: {error.get('message') or response.text}"
    body = {"type": "error", "error": {"type": kind, "message": message}}
    cls = _STATUS_ERRORS.get(response.status_code)
    if cls is None:
        cls = InternalServerError if response.status_code >= 500 else APIStatusError
    return cls(message, response=response, body=body)


def stream_error(response: httpx2.Response, error: Mapping[str, Any]) -> APIStatusError:
    message = f"Gemini stream error {error.get('code', '')}: {error.get('message', '')}"
    return APIStatusError(message, response=response, body={"type": "error", "error": {"type": "api_error", "message": message}})


class Accumulator:
    def __init__(self, model: str, response: httpx2.Response):
        self.model = model
        self.response = response
        self.blocks: list[dict[str, Any]] = []
        self.status: str | None = None
        self.usage: dict[str, Any] = {}
        self._index: dict[int, int] = {}
        self._args: dict[int, str] = {}

    def feed(self, event: Mapping[str, Any]) -> list[Any]:
        kind = event.get("event_type")
        if kind == "error":
            raise stream_error(self.response, event.get("error") or {})
        if kind == "interaction.completed":
            interaction = event.get("interaction") or {}
            self.status = interaction.get("status")
            self.usage = interaction.get("usage") or {}
            return []
        if kind == "step.start":
            return self._start(event["index"], event.get("step") or {})
        index = self._index.get(event.get("index", -1))
        if index is None:
            return []
        if kind == "step.delta":
            return self._delta(index, event.get("delta") or {})
        if kind == "step.stop":
            if index in self._args:
                self.blocks[index]["input"] = json.loads(self._args.pop(index) or "{}")
            return [ParsedContentBlockStopEvent(type="content_block_stop", index=index, content_block=self._block(index).model_dump())]
        return []

    def _start(self, step_index: int, step: Mapping[str, Any]) -> list[Any]:
        kind = step.get("type")
        if kind == "thought":
            block = {"type": "thinking", "thinking": "", "signature": step.get("signature") or ""}
        elif kind == "model_output":
            block = {"type": "text", "text": ""}
        elif kind == "function_call":
            block = {"type": "tool_use", "id": step["id"], "name": step["name"], "input": step.get("arguments") or {}}
        else:
            return []
        index = self._index[step_index] = len(self.blocks)
        self.blocks.append(block)
        start = {**block, "input": {}} if kind == "function_call" else block
        return [RawContentBlockStartEvent(type="content_block_start", index=index, content_block=self._block_of(start))]

    def _delta(self, index: int, delta: Mapping[str, Any]) -> list[Any]:
        block, kind = self.blocks[index], delta.get("type")
        if kind == "text":
            block["text"] += delta["text"]
            out: Any = TextDelta(type="text_delta", text=delta["text"])
        elif kind == "thought_summary":
            text = (delta.get("content") or {}).get("text", "")
            block["thinking"] += text
            out = ThinkingDelta(type="thinking_delta", thinking=text)
        elif kind == "thought_signature":
            block["signature"] += delta["signature"]
            out = SignatureDelta(type="signature_delta", signature=delta["signature"])
        elif kind == "arguments_delta":
            self._args[index] = self._args.get(index, "") + delta["arguments"]
            out = InputJSONDelta(type="input_json_delta", partial_json=delta["arguments"])
        else:
            return []
        return [RawContentBlockDeltaEvent(type="content_block_delta", index=index, delta=out)]

    def _block_of(self, block: Mapping[str, Any]) -> TextBlock | ThinkingBlock | ToolUseBlock:
        if block["type"] == "thinking":
            return ThinkingBlock(type="thinking", thinking=block["thinking"], signature=SIGNATURE_PREFIX + block["signature"])
        if block["type"] == "tool_use":
            return ToolUseBlock(type="tool_use", id=block["id"], name=block["name"], input=block["input"])
        return TextBlock(type="text", text=block["text"])

    def _block(self, index: int) -> TextBlock | ThinkingBlock | ToolUseBlock:
        return self._block_of(self.blocks[index])

    def message(self) -> Message:
        content = [self._block(i) for i in range(len(self.blocks))]
        if any(b.type == "tool_use" for b in content):
            stop: StopReason | None = "tool_use"
        elif self.status in ("failed", "cancelled"):
            raise stream_error(self.response, {"code": self.status, "message": "interaction ended without output"})
        else:
            stop = _STOP_REASONS.get(self.status or "", "end_turn" if self.status else None)
        cached = self.usage.get("total_cached_tokens", 0)
        return Message(
            id=f"gemini_{uuid.uuid4().hex}",
            type="message",
            role="assistant",
            model=self.model,
            content=content,
            stop_reason=stop,
            stop_sequence=None,
            usage=Usage(
                input_tokens=self.usage.get("total_input_tokens", 0) - cached,
                output_tokens=self.usage.get("total_output_tokens", 0) + self.usage.get("total_thought_tokens", 0),
                cache_read_input_tokens=cached,
                cache_creation_input_tokens=0,
            ),
        )
