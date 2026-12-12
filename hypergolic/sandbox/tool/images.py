"""Attach in-sandbox image files to a `cmd` tool result.

A command that wants the model to *see* an image prints a sentinel line:

    HYPERGOLIC_IMAGE:/absolute/path.png

The host fetches each file over a quiet follow-up exec (no output streaming —
base64 must never flood the UI), re-encodes it within provider limits, and
appends real image blocks to the tool result.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from hypergolic.attachments.processing import build_image_block, media_type_for_path
from hypergolic.json_types import JsonObject

logger = logging.getLogger(__name__)

SENTINEL = "HYPERGOLIC_IMAGE:"
MAX_IMAGES = 4

FetchFile = Callable[[str], Awaitable[bytes]]


async def extract_image_blocks(
    stdout: str,
    fetch: FetchFile,
    *,
    max_images: int = MAX_IMAGES,
) -> tuple[str, list[JsonObject]]:
    """Replace column-0 sentinel lines in *stdout* with notes; return image blocks.

    Failures degrade to an inline note rather than failing the exec: the
    command's real output is still the primary result.
    """
    if SENTINEL not in stdout:
        return stdout, []

    blocks: list[JsonObject] = []
    out_lines: list[str] = []
    for line in stdout.splitlines():
        if not line.startswith(SENTINEL):
            out_lines.append(line)
            continue
        path = line[len(SENTINEL):].strip()
        note = await _attach(path, blocks, fetch, max_images=max_images)
        out_lines.append(note)
    tail = "\n" if stdout.endswith("\n") else ""
    return "\n".join(out_lines) + tail, blocks


async def _attach(
    path: str,
    blocks: list[JsonObject],
    fetch: FetchFile,
    *,
    max_images: int,
) -> str:
    if len(blocks) >= max_images:
        return f"[image {path}: skipped, max {MAX_IMAGES} images per command]"
    media_type = media_type_for_path(path)
    if media_type is None:
        return f"[image {path}: unsupported extension]"
    try:
        data = await fetch(path)
        block = build_image_block(data, media_type)
    except Exception as e:
        logger.warning("Image attach failed for %s", path, exc_info=True)
        return f"[image {path}: {e}]"
    blocks.append(block)
    return f"[image attached: {path}]"
