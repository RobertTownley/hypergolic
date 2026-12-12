
from hypergolic.prompts.blocks import PromptBlock
from hypergolic.sessions import session_rows


def _decode_blocks(stored: list[dict[str, str]] | None) -> list[PromptBlock] | None:
    if not stored:
        return None
    return [PromptBlock(source=b["source"], text=b["text"]) for b in stored]


def _encode_blocks(blocks: list[PromptBlock]) -> list[dict[str, str]]:
    return [{"source": b.source, "text": b.text} for b in blocks]


def load_prompt_blocks(session_id: str) -> list[PromptBlock] | None:
    return _decode_blocks(session_rows.fetch_prompt_blocks(session_id))


async def aload_prompt_blocks(session_id: str) -> list[PromptBlock] | None:
    return _decode_blocks(await session_rows.afetch_prompt_blocks(session_id))


def save_prompt_blocks(session_id: str, blocks: list[PromptBlock]) -> None:
    session_rows.update(session_id, prompt_blocks=_encode_blocks(blocks))


async def asave_prompt_blocks(session_id: str, blocks: list[PromptBlock]) -> None:
    await session_rows.aupdate(session_id, prompt_blocks=_encode_blocks(blocks))
