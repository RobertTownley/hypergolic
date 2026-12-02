"""System-prompt blocks: the base prompt and each appended user-guidance block."""

from __future__ import annotations

from hypergolic.harness.app.prompts import _SystemPrompt, _Unset
from hypergolic.harness.catalog.content import (
    Body,
    file_body,
    generated_body,
    prompt_body,
)
from hypergolic.harness.catalog.graph import Graph
from hypergolic.harness.catalog.schemas import BuildingBlock


def _system_prompt_body(block: _SystemPrompt, id: str) -> Body:
    if block.path:
        return file_body(block.path)
    return generated_body(block.text or "", f"prompt:{id} (inline prompt)")


def _base_body(graph: Graph) -> tuple[str, Body] | None:
    from hypergolic.prompts.builder import _GENERALIST_MD

    override = graph.app._system_prompt
    if override is None:
        return None
    if not isinstance(override, _Unset):
        return "Base system prompt (overridden with set_system_prompt)", _system_prompt_body(override, "base")
    base_role = graph.app.get_role("generalist")
    body = prompt_body(base_role, graph.app, "role") if base_role else file_body(_GENERALIST_MD)
    return "Base system prompt every session starts from", body


def add_prompts(graph: Graph) -> None:
    base = _base_body(graph)
    if base is not None:
        description, body = base
        graph.add(BuildingBlock(kind="prompt", id="base", name="Base prompt", description=description, **body))
    for i, block in enumerate(graph.app._appended_prompts, start=1):
        graph.add(BuildingBlock(
            kind="prompt", id=f"user-guidance-{i}", name=f"User guidance {i}",
            description="Appended after the base prompt (append_system_prompt)",
            **_system_prompt_body(block, f"user-guidance-{i}"),
        ))
