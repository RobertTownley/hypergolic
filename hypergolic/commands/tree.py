from __future__ import annotations

from typing import Any

from hypergolic.commands.argv import parser_for
from hypergolic.commands.flag_parser import GrammarError, flag_parser, flag_usage
from hypergolic.commands.parsers import ParseFn, no_args
from hypergolic.harness.primitives.approval import TotalPolicy
from hypergolic.harness.primitives.tool import Tool
from hypergolic.harness.primitives.tool_group import ToolGroup

INHERITED = ("approval", "eval_behavior", "approval_view")

Path = tuple[str, ...]


def inherit(inherited: dict[str, Any], node: ToolGroup) -> dict[str, Any]:
    return {**inherited, **{f: getattr(node, f) for f in INHERITED if f in node.model_fields_set}}


def qualify(tool: Tool, path: Path, inherited: dict[str, Any], origin: str) -> Tool:
    update = {f: v for f, v in inherited.items() if f not in tool.model_fields_set}
    update["id"] = ".".join(path)
    update["origin"] = origin
    if tool.parse is None:
        update["parse"] = _parser(tool)
    command = " ".join(path)
    if tool.usage:
        update["usage"] = f"{command} {tool.usage}"
    elif tool.input_schema is not None and tool.argv is None:
        update["usage"] = flag_usage(command, tool.input_schema)
    else:
        update["usage"] = command
    return tool.model_copy(update=update)


def leaves(root: Tool) -> dict[Path, Tool]:
    if not isinstance(root, ToolGroup):
        return {(root.id,): root}
    out: dict[Path, Tool] = {}

    def walk(node: ToolGroup, path: Path, inherited: dict[str, Any]) -> None:
        inherited = inherit(inherited, node)
        for child in node.children:
            child_path = (*path, child.id)
            if isinstance(child, ToolGroup):
                walk(child, child_path, inherited)
            else:
                out[child_path] = qualify(child, child_path, inherited, root.origin)

    walk(root, (root.id,), {})
    return out


def _parser(tool: Tool) -> ParseFn:
    if tool.input_schema is None:
        return no_args(None)
    if tool.argv is not None:
        return parser_for(tool.argv, tool.input_schema)
    return flag_parser(tool.input_schema)


def _effective(tool: Tool, inherited: dict[str, Any]) -> Tool:
    if "approval" in tool.model_fields_set or "approval" not in inherited:
        return tool
    return tool.model_copy(update={"approval": inherited["approval"]})


def always_denied(tool: Tool) -> bool:
    policy = tool.approval_policy
    return isinstance(policy, TotalPolicy) and policy.decision == "DENY"


def group_usage(root: ToolGroup) -> str:
    try:
        return "\n".join(leaf.usage for leaf in leaves(root).values())
    except GrammarError:
        return root.id


def problems(root: Tool) -> list[str]:
    if not isinstance(root, ToolGroup):
        return []
    found: list[str] = []

    def walk(node: ToolGroup, path: Path, inherited: dict[str, Any]) -> None:
        inherited = inherit(inherited, node)
        if not node.children:
            found.append(f"tool group '{' '.join(path)}' has no children")
        for child in node.children:
            child_path = (*path, child.id)
            if isinstance(child, ToolGroup):
                walk(child, child_path, inherited)
            elif child.run is None and not always_denied(_effective(child, inherited)):
                found.append(
                    f"'{' '.join(child_path)}' has no run; give it one or "
                    "approval=always(\"DENY\", reason)"
                )
            elif child.argv is not None and not child.usage:
                found.append(f"'{' '.join(child_path)}' declares argv, so it must declare usage")

    walk(root, (root.id,), {})
    if not found:
        try:
            leaves(root)
        except GrammarError as exc:
            found.append(f"tool group '{root.id}': {exc}")
    return found
