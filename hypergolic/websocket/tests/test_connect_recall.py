
from anthropic.types import MessageParam

from hypergolic.json_types import JsonObject
from hypergolic.messages.types import UNSUMMARIZED_CONTENT_PREFIX
from hypergolic.websocket.connect import _user_messages
from hypergolic.websocket.schemas import ConnectMessage
from tests.helpers.blocks import first_text


def _request(content_blocks: list[JsonObject] | None = None) -> ConnectMessage:
    return ConnectMessage(message="my question", content_blocks=content_blocks)


def _content(message: MessageParam):
    content = message["content"]
    assert not isinstance(content, str)
    return list(content)


def test_recall_blocks_split_into_synthesized_message():
    request = _request([{"type": "summary_recall", "text": "old transcript"}])
    messages = _user_messages(request)
    assert len(messages) == 2
    recall_text = first_text(_content(messages[0]))
    assert recall_text.startswith(UNSUMMARIZED_CONTENT_PREFIX)
    assert recall_text.endswith("old transcript")
    assert _content(messages[1])[-1] == {"type": "text", "text": "my question"}


def test_plain_message_stays_single():
    messages = _user_messages(_request())
    assert len(messages) == 1
    assert _content(messages[0]) == [{"type": "text", "text": "my question"}]
