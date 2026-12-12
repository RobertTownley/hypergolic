"""Rendering a command declaration into the docs the agent reads.

``--help`` answers *how*; it is generated from ``usage``, the input and output
schemas, and ``examples``, so it can never drift from what the broker will
accept. ``description`` answers *when*, and is the only thing pushed into the
system prompt.

The README additionally states provenance and approval posture. The latter is
load-bearing for autonomy: an agent that knows which calls will block on a human
can front-load unattended work and batch the gated ones.
"""

from __future__ import annotations

from types import UnionType
from typing import Any, Union, get_args, get_origin

from pydantic import BaseModel, RootModel

from hypergolic.commands.tree import leaves
from hypergolic.harness.primitives.approval import (
    ApprovalContext,
    ToolApprovalDecision,
    TotalPolicy,
)
from hypergolic.harness.primitives.tool import Tool
from hypergolic.harness.primitives.tool_group import ToolGroup


def _type_name(annotation: Any) -> str:
    members = getattr(annotation, "__members__", None)
    if members:
        return "|".join(str(m.value) for m in members.values())
    origin = get_origin(annotation)
    if origin is not None:
        inner = [_type_name(a) for a in get_args(annotation)]
        if origin in (Union, UnionType):
            return "|".join(part for part in inner if part != "NoneType") + (
                "?" if "NoneType" in inner else ""
            )
        origin_name = getattr(origin, "__name__", str(origin))
        return f"{origin_name}[{'|'.join(inner)}]" if inner else origin_name
    return getattr(annotation, "__name__", None) or str(annotation)


def _field_lines(model: type[BaseModel] | None) -> list[str]:
    """Describe inputs from the model, not from a JSON schema dump: ``usage``
    already says how to *pass* them, so all that is left is what each means."""
    if model is None or issubclass(model, RootModel):
        return []
    lines = []
    for name, field in model.model_fields.items():
        bits = [f"- `{name}`", f"({_type_name(field.annotation)})"]
        if not field.is_required():
            bits.append(f"default `{field.get_default(call_default_factory=True)!r}`")
        if field.description:
            bits.append(f"\u2014 {field.description}")
        lines.append(" ".join(bits))
    return lines


_DECISION_TEXT = {
    "ALLOW": "auto-approved",
    "DENY": "always denied",
    "REQUIRE_APPROVAL": "requires human approval",
}


def _total_decision(command: Tool) -> ToolApprovalDecision | None:
    if not isinstance(command.approval_policy, TotalPolicy):
        return None
    try:
        return command.approval_policy(ApprovalContext(input=None, session=None))
    except Exception:
        return None


def resolved_decision(command: Tool) -> ToolApprovalDecision | None:
    """The command's posture when it can be known without an invocation.

    Only a *total* policy — one ``always()`` built — answers here. Probing an
    arbitrary callable with an empty context would report whatever branch it
    takes when it cannot see the input, which is how a command that gates
    ``--force`` ends up documented as auto-approved. ``None`` means the policy
    classifies per argument, which is a real answer rather than a failure.
    """
    return _total_decision(command) if command.invocable else None


def approval_label(command: Tool, routable: bool | None = None) -> str:
    if isinstance(command, ToolGroup):
        return f"per subcommand \u2014 `{command.id} --help` lists each"
    if not (command.invocable if routable is None else routable):
        return "n/a \u2014 documentation only"
    decision = _total_decision(command)
    if decision is None:
        return "depends on the arguments \u2014 read `source` for the policy"
    text = _DECISION_TEXT.get(decision.decision, decision.decision)
    if decision.decision == "ALLOW":
        text += " (no human in the loop)"
    if decision.reason:
        text = f"{text} \u2014 {decision.reason}"
    return text


def approval_tag(command: Tool) -> str:
    decision = _total_decision(command)
    if decision is None:
        return "approval depends on arguments"
    text = _DECISION_TEXT.get(decision.decision, decision.decision.lower())
    return f"{text}: {decision.reason}" if decision.reason else text


def _entries(children: list[Tool], path: tuple[str, ...], table: dict[tuple[str, ...], Tool]) -> list[str]:
    lines: list[str] = []
    for child in children:
        child_path = (*path, child.id)
        if isinstance(child, ToolGroup):
            lines += _entries(child.children, child_path, table)
        else:
            leaf = table[child_path]
            lines.append(f"- `{leaf.usage}` \u2014 {leaf.description} ({approval_tag(leaf)})")
    return lines


def group_readme(
    group: ToolGroup,
    path: tuple[str, ...] | None = None,
    table: dict[tuple[str, ...], Tool] | None = None,
) -> str:
    path = path or (group.id,)
    table = table if table is not None else leaves(group)
    title = " ".join(path)
    lines = [f"# {title}", "", group.description, ""]
    if group.tags:
        lines += [f"Tags: {', '.join(group.tags)}", ""]
    direct = [c for c in group.children if not isinstance(c, ToolGroup)]
    if direct:
        lines += ["## Commands", "", *_entries(direct, path, table), ""]
    for sub in (c for c in group.children if isinstance(c, ToolGroup)):
        sub_path = (*path, sub.id)
        lines += [f"## {' '.join(sub_path)}", "", sub.description, ""]
        lines += [*_entries(sub.children, sub_path, table), ""]
    lines += [f"`{title} <command> --help` shows a command's arguments.", ""]
    if group.guidance:
        lines += ["## Guidance", "", group.guidance.strip(), ""]
    return "\n".join(lines)


def readme(command: Tool, title: str | None = None, routable: bool | None = None) -> str:
    """The generated ``/tools/<id>/README.md``, also what ``--help`` prints."""
    if isinstance(command, ToolGroup):
        return group_readme(command)
    routable = command.invocable if routable is None else routable
    lines = [f"# {title or command.id}", "", command.description, ""]
    if command.tags:
        lines += [f"Tags: {', '.join(command.tags)}", ""]
    if routable:
        lines += ["## Usage", "", "```", command.usage or command.id, "```", ""]
    else:
        lines += [
            "Documentation only \u2014 there is no `/tools/bin/" + command.id + "` to run.",
            "",
        ]

    fields = _field_lines(command.input_schema)
    if fields:
        lines += ["## Arguments", "", *fields, ""]

    out_fields = _field_lines(command.output_schema)
    if out_fields:
        lines += ["## Output", "", *out_fields, ""]

    if command.examples:
        lines += ["## Examples", ""]
        for example in command.examples:
            lines += ["```bash", example.command, "```"]
            if example.note:
                lines += ["", example.note, ""]
            else:
                lines.append("")

    if routable:
        lines += [
            "## Execution",
            "",
            f"- approval: {approval_label(command, routable)}",
            "",
        ]

    if command.guidance:
        lines += ["## Guidance", "", command.guidance.strip(), ""]

    return "\n".join(lines)


def index_line(command: Tool) -> str:
    """One line for ``/tools/index.md`` and the system prompt's relevance index."""
    marker = "" if command.invocable else " (docs only)"
    return f"{command.id}{marker} \u2014 {command.description}"


def index_markdown(commands: dict[str, Tool]) -> str:
    lines = [
        "# /tools",
        "",
        "One directory per command. `bin/<name>` exists when the command is",
        "invocable; a directory without one is documentation. `<name>/README.md`",
        "is what `<name> --help` prints; `<name>/source` symlinks to the real",
        "implementation, so it cannot drift.",
        "",
        "`apropos <what you are trying to do>` searches this list plus the tags,",
        "guidance and examples it does not show.",
        "",
    ]
    for name in sorted(commands):
        lines.append(f"- {index_line(commands[name])}")
    return "\n".join(lines) + "\n"
