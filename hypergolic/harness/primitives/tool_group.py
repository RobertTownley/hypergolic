from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from pydantic import Field, model_validator

from hypergolic.harness.primitives.tool import Tool

_LEAF_ONLY = ("run", "input_schema", "output_schema", "parse", "argv", "validate_tool_call")


class ToolGroup(Tool):
    name: str = ""
    children: list[Tool] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_group(self) -> ToolGroup:
        if not self.name:
            self.name = self.id
        declared = [f for f in _LEAF_ONLY if getattr(self, f) is not None]
        if declared:
            raise ValueError(
                f"ToolGroup '{self.id}' cannot declare {', '.join(declared)}; "
                "put it on a child Tool"
            )
        _check_children(self.id, self.children)
        return self

    def add_group(self, group: ToolGroup) -> ToolGroup:
        _check_children(self.id, [*self.children, group])
        self.children.append(group)
        return group

    def add_tool(self, tool: Tool) -> Tool:
        _check_children(self.id, [*self.children, tool])
        self.children.append(tool)
        return tool

    def child(self, child_id: str) -> Tool | None:
        return next((c for c in self.children if c.id == child_id), None)

    @property
    def invocable(self) -> bool:
        return bool(self.children)

    def source_file(self) -> Path | None:
        return next((p for c in self.children if (p := c.source_file()) is not None), None)


def _check_children(group_id: str, children: Iterable[Tool]) -> None:
    seen: set[str] = set()
    for child in children:
        if "." in child.id or " " in child.id or not child.id:
            raise ValueError(
                f"'{child.id}' in ToolGroup '{group_id}' must be one segment: no dots or spaces"
            )
        if child.id in seen:
            raise ValueError(f"ToolGroup '{group_id}' has two children named '{child.id}'")
        seen.add(child.id)
