"""Tests for hypergolic.tools.tokens."""

from unittest.mock import MagicMock

from hypergolic.tools import tokens


def test_count_tokens_empty():
    assert tokens.count_tokens("") == 0


def test_count_tokens_uses_tiktoken_when_available(monkeypatch):
    fake_enc = MagicMock()
    fake_enc.encode.return_value = [1, 2, 3, 4]
    monkeypatch.setattr(tokens, "_encoding", lambda: fake_enc)

    assert tokens.count_tokens("hello world") == 4
    fake_enc.encode.assert_called_once_with("hello world", disallowed_special=())


def test_count_tokens_falls_back_when_encoding_unavailable(monkeypatch):
    monkeypatch.setattr(tokens, "_encoding", lambda: None)

    count = tokens.count_tokens("def foo(bar: int) -> int:\n    return bar + 1\n")
    assert 8 <= count <= 25


def test_count_result_tokens_handles_str_and_blocks(monkeypatch):
    fake_enc = MagicMock()
    fake_enc.encode.side_effect = lambda text, **_kw: list(range(len(text.split())))
    monkeypatch.setattr(tokens, "_encoding", lambda: fake_enc)

    assert tokens.count_result_tokens("one two three") == 3
    assert tokens.count_result_tokens([
        {"type": "text", "text": "alpha beta"},
        {"type": "image", "source": {"data": "ignored"}},
        {"type": "text", "text": "gamma"},
    ]) == 3
    assert tokens.count_result_tokens(None) == 0
