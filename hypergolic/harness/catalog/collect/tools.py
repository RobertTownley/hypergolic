from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from hypergolic.commands.docs import approval_label, domain_label, readme
from hypergolic.harness.catalog.content import generated_body
from hypergolic.harness.catalog.graph import Graph
from hypergolic.harness.catalog.paths import (
    container_path,
    harness_relative,
    is_builtin,
)
from hypergolic.harness.catalog.schemas import BuildingBlock
from hypergolic.harness.primitives.tool import Tool


def _details(tool: Tool, source: str | None) -> dict[str, str]:
    if tool.invocable:
        details = {"runs on": domain_label(tool), "approval": approval_label(tool)}
    else:
        details = {"invocable": "no — documentation only"}
    if source:
        details["source"] = source
    if tool.usage:
        details["usage"] = tool.usage
    return details


def add_tool(graph: Graph, tool: Tool, origin: str) -> None:
    if graph.has("tool", tool.id):
        return
    source = tool.source_file()
    try:
        content = readme(tool.model_copy(update={"origin": origin}))
    except Exception as exc:
        content = f"<!-- README could not be rendered: {exc} -->"
    # The README is generated; the module that declares the tool is its editable home.
    body = generated_body(content, container_path(source) if source else f"tool:{tool.id} (generated)")
    body.update(harness_path=harness_relative(source) if source else None, builtin=is_builtin(source))
    graph.add(BuildingBlock(
        kind="tool", id=tool.id, name=tool.name, description=tool.description,
        tags=list(tool.tags), origin=origin,
        details=_details(tool, container_path(source) if source else None),
        **body,
    ))


def add_tools(graph: Graph, tools: Iterable[Any], origin: str) -> list[str]:
    """Adds each Tool and returns their ids; non-Tool entries (role tool factories) are skipped."""
    ids = []
    for t in tools:
        if isinstance(t, Tool):
            add_tool(graph, t, origin)
            ids.append(t.id)
    return ids
