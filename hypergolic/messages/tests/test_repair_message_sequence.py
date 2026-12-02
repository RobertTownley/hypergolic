"""Tests for repair_message_sequence in hypergolic.messages.repair."""

from typing import Any, cast

from anthropic.types import MessageParam, TextBlockParam, ToolUseBlockParam

from hypergolic.messages.repair import repair_message_sequence


def _user(text: str) -> MessageParam:
    block: TextBlockParam = {"type": "text", "text": text}
    return {"role": "user", "content": [block]}


def _assistant(text: str) -> MessageParam:
    block: TextBlockParam = {"type": "text", "text": text}
    return {"role": "assistant", "content": [block]}


def _assistant_tool_use(tool_id: str) -> MessageParam:
    block: ToolUseBlockParam = {"type": "tool_use", "id": tool_id, "name": "test", "input": {}}
    return {"role": "assistant", "content": [block]}


def _content_list(msg: MessageParam) -> list[Any]:
    return cast(list[Any], msg["content"])


def test_no_repair_needed():
    msgs = [_user("hello"), _assistant("hi")]
    result = repair_message_sequence(msgs)
    assert len(result) == 2
    assert result[0]["role"] == "user"
    assert result[1]["role"] == "assistant"


def test_consecutive_user_messages_merged():
    msgs = [_user("a"), _user("b")]
    result = repair_message_sequence(msgs)
    assert len(result) == 1
    assert result[0]["role"] == "user"
    assert len(_content_list(result[0])) == 2


def test_consecutive_assistant_messages_merged():
    msgs = [_user("start"), _assistant("a"), _assistant("b")]
    result = repair_message_sequence(msgs)
    assert len(result) == 2
    assert result[1]["role"] == "assistant"
    assert len(_content_list(result[1])) == 2


def test_assistant_tool_use_followed_by_assistant_inserts_synthetic():
    msgs = [_user("go"), _assistant_tool_use("tool_1"), _assistant("done")]
    result = repair_message_sequence(msgs)
    # user, assistant(tool_use), user(synthetic tool_result), assistant(done)
    assert len(result) == 4
    assert result[2]["role"] == "user"
    content = _content_list(result[2])
    tool_result = content[0]
    assert tool_result["type"] == "tool_result"
    assert tool_result["tool_use_id"] == "tool_1"
    assert tool_result["is_error"] is True


def test_trailing_tool_use_gets_synthetic_result():
    msgs = [_user("go"), _assistant_tool_use("tool_2")]
    result = repair_message_sequence(msgs)
    assert len(result) == 3
    assert result[2]["role"] == "user"
    content = _content_list(result[2])
    assert content[0]["tool_use_id"] == "tool_2"


def test_string_content_converted_to_blocks():
    msg: MessageParam = {"role": "user", "content": "hello"}
    msgs = [msg, _user("world")]
    result = repair_message_sequence(msgs)
    assert len(result) == 1
    content = _content_list(result[0])
    assert content[0] == {"type": "text", "text": "hello"}
    assert content[1] == {"type": "text", "text": "world"}


def test_none_message_ids_handled():
    msgs = [_user("a"), _user("b")]
    # message_ids with None entries should not crash
    result = repair_message_sequence(msgs, session_id="s1", message_ids=[None, None])
    assert len(result) == 1


def _tool_result(tool_id: str) -> MessageParam:
    return cast(
        MessageParam,
        {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": tool_id, "content": [{"type": "text", "text": "ok"}]}],
        },
    )


def test_user_message_missing_tool_result_gets_synthetic_prepended():
    """Restart-during-approval shape: assistant tool_use, then a fresh user prompt."""
    msgs = [_user("start"), _assistant_tool_use("tid-1"), _user("are you there?")]
    result = repair_message_sequence(msgs)
    assert len(result) == 3
    blocks = _content_list(result[2])
    assert blocks[0]["type"] == "tool_result"
    assert blocks[0]["tool_use_id"] == "tid-1"
    assert blocks[0]["is_error"] is True
    assert blocks[1] == {"type": "text", "text": "are you there?"}


def test_user_message_with_partial_tool_results_gets_missing_prepended():
    tool_uses: list[Any] = [
        {"type": "tool_use", "id": "tid-1", "name": "test", "input": {}},
        {"type": "tool_use", "id": "tid-2", "name": "test", "input": {}},
    ]
    msgs = [
        _user("start"),
        cast(MessageParam, {"role": "assistant", "content": tool_uses}),
        _tool_result("tid-1"),
    ]
    result = repair_message_sequence(msgs)
    assert len(result) == 3
    blocks = _content_list(result[2])
    result_ids = [b["tool_use_id"] for b in blocks if b["type"] == "tool_result"]
    assert set(result_ids) == {"tid-1", "tid-2"}


def test_user_message_with_complete_tool_results_untouched():
    msgs = [_user("start"), _assistant_tool_use("tid-1"), _tool_result("tid-1")]
    result = repair_message_sequence(msgs)
    assert len(result) == 3
    assert len(_content_list(result[2])) == 1


def test_empty_content_message_stubbed():
    msgs = [_user("start"), cast(MessageParam, {"role": "assistant", "content": []})]
    result = repair_message_sequence(msgs)
    assert _content_list(result[1]) == [{"type": "text", "text": "(empty message)"}]


def test_empty_string_content_stubbed():
    msgs: list[MessageParam] = [_user("start"), {"role": "assistant", "content": ""}]
    result = repair_message_sequence(msgs)
    assert _content_list(result[1]) == [{"type": "text", "text": "(empty message)"}]
