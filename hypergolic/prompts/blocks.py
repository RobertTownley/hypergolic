from collections.abc import Sequence
from dataclasses import dataclass

from anthropic.types import TextBlockParam

_PER_DISPATCH_SOURCES = frozenset({"Dispatch context", "Conclude instruction"})


@dataclass
class PromptBlock:
    source: str
    text: str

    def to_text_block(self) -> TextBlockParam:
        return {"type": "text", "text": self.text.rstrip() + "\n\n"}


def to_text_blocks(blocks: list[PromptBlock]) -> list[TextBlockParam]:
    return [block.to_text_block() for block in blocks]


def to_system_blocks(
    frozen: Sequence[PromptBlock], live: Sequence[PromptBlock] = ()
) -> list[TextBlockParam]:
    out = [block.to_text_block() for block in (*frozen, *live)]
    shared_end = -1
    for i, block in enumerate(frozen):
        if block.source not in _PER_DISPATCH_SOURCES and block.text.strip():
            shared_end = i
    if shared_end >= 0:
        out[shared_end] = {**out[shared_end], "cache_control": {"type": "ephemeral"}}
    return out
