"""The reviewable body of a block and where it lives."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, TypedDict

from hypergolic.harness.catalog.paths import (
    container_path,
    harness_relative,
    is_builtin,
    language,
)
from hypergolic.harness.primitives.bundles import resolve_prompt
from hypergolic.harness.primitives.prompts import PromptMixin

logger = logging.getLogger(__name__)


class Body(TypedDict):
    content: str
    path: str
    content_is_file: bool
    harness_path: str | None
    language: str
    builtin: bool


def file_body(path: str | Path) -> Body:
    file = Path(path).expanduser()
    return Body(
        content=file.read_text() if file.is_file() else "",
        path=container_path(file),
        content_is_file=file.is_file(),
        harness_path=harness_relative(file),
        language=language(file),
        builtin=is_builtin(file),
    )


def generated_body(content: str, label: str, language: str = "markdown") -> Body:
    return Body(
        content=content,
        path=label,
        content_is_file=False,
        harness_path=None,
        language=language,
        builtin=False,
    )


def safe_prompt(obj: Any, app: Any, what: str) -> str:
    """The resolved prompt; a broken ``prompt_fn`` becomes a note, not a gap in the catalog."""
    try:
        return resolve_prompt(obj, app) or ""
    except Exception as exc:
        logger.warning("Could not resolve prompt for %s", what, exc_info=True)
        return f"<!-- prompt could not be resolved: {exc} -->"


def _layer_sources(obj: PromptMixin) -> str:
    sources: list[str] = [
        container_path(layer.path) if layer.path is not None else "inline"
        for layer in obj._prepended_prompts
    ]
    if obj.prompt_fn is not None:
        sources.append("prompt_fn")
    elif obj.prompt is not None:
        sources.append("inline")
    elif obj.prompt_path is not None:
        sources.append(container_path(obj.prompt_path))
    sources.extend(
        container_path(layer.path) if layer.path is not None else "inline"
        for layer in obj._appended_prompts
    )
    return " + ".join(sources) if sources else "layered prompt"


def prompt_body(obj: Any, app: Any, kind: str) -> Body:
    """Body for anything with prompt / prompt_path / prompt_fn and optional layers."""
    if isinstance(obj, PromptMixin) and obj.has_prompt_layers():
        label = f"{kind}:{obj.id} ({_layer_sources(obj)})"
        return generated_body(safe_prompt(obj, app, f"{kind} '{obj.id}'"), label)
    if obj.prompt_fn is None and obj.prompt is None and obj.prompt_path:
        return file_body(obj.prompt_path)
    source = "prompt_fn" if obj.prompt_fn is not None else "inline prompt"
    return generated_body(safe_prompt(obj, app, f"{kind} '{obj.id}'"), f"{kind}:{obj.id} ({source})")
