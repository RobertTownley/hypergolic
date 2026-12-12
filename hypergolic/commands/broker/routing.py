from __future__ import annotations

import difflib
from typing import Any

from hypergolic.commands.docs import group_readme, readme
from hypergolic.commands.parsers import UsageError
from hypergolic.commands.tree import inherit, leaves, qualify
from hypergolic.harness.primitives.tool import Tool
from hypergolic.harness.primitives.tool_group import ToolGroup

HELP_FLAGS = ("--help", "-h")


class HelpRequested(Exception):
    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.text = text


def route(root: Tool, argv: list[str]) -> tuple[Tool, list[str], str]:
    if not isinstance(root, ToolGroup):
        return root, argv, root.id
    node: ToolGroup = root
    path: list[str] = [root.id]
    inherited: dict[str, Any] = {}
    i = 0
    while True:
        inherited = inherit(inherited, node)
        if i >= len(argv) or argv[i] in HELP_FLAGS:
            raise HelpRequested(group_readme(node, tuple(path), leaves(root)))
        token = argv[i]
        child = node.child(token)
        if child is None:
            raise UsageError(_unknown(node, path, token))
        path.append(token)
        i += 1
        if not isinstance(child, ToolGroup):
            break
        node = child
    leaf = qualify(child, tuple(path), inherited, root.origin)
    rest = argv[i:]
    label = " ".join(path)
    flags = rest[: rest.index("--")] if "--" in rest else rest
    if any(a in HELP_FLAGS for a in flags):
        raise HelpRequested(readme(leaf, title=label, routable=True))
    return leaf, rest, label


def _unknown(node: ToolGroup, path: list[str], token: str) -> str:
    names = [c.id for c in node.children]
    close = difflib.get_close_matches(token, names, n=1)
    hint = f" Did you mean `{close[0]}`?" if close else ""
    where = " ".join(path)
    return f"`{where}` has no `{token}`.{hint} Choose one of: {', '.join(names)}. `{where} --help` lists them."
