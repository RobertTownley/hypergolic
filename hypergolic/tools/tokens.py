"""Token counting for tool outputs, using tiktoken with an offline fallback."""

from functools import lru_cache
import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

_ENCODING_NAME = "cl100k_base"
# BPE-like pre-tokenization fallback used when tiktoken is not yet synced into
# an editable environment or its vocab cannot be fetched offline.
_FALLBACK_RE = re.compile(r"[A-Za-z_]{1,4}|[0-9]{1,3}|[^\sA-Za-z0-9_]|\n")


@lru_cache(maxsize=1)
def _encoding() -> Any | None:
    try:
        import tiktoken

        return tiktoken.get_encoding(_ENCODING_NAME)
    except Exception:
        logger.debug("tiktoken %s unavailable; using fallback estimator", _ENCODING_NAME, exc_info=True)
        return None


def _fallback_count(text: str) -> int:
    return len(_FALLBACK_RE.findall(text))


def count_tokens(text: str) -> int:
    """Count tokens in *text* with tiktoken (cl100k_base), falling back offline."""
    if not text:
        return 0
    enc = _encoding()
    if enc is not None:
        return len(enc.encode(text, disallowed_special=()))
    return _fallback_count(text)


def count_result_tokens(content: Any) -> int:
    """Count text tokens in a tool_result ``content`` payload."""
    if isinstance(content, str):
        return count_tokens(content)
    if not isinstance(content, list):
        return 0
    total = 0
    for block in content:
        if isinstance(block, dict) and block.get("type") == "text":
            text = block.get("text")
            if isinstance(text, str):
                total += count_tokens(text)
    return total
