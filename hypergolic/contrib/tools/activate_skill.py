from __future__ import annotations

import asyncio

from pydantic import Field

from hypergolic.harness.primitives.approval import always
from hypergolic.harness.primitives.eval_behavior import always_execute
from hypergolic.harness.primitives.results import InputSchema, ToolResult
from hypergolic.harness.primitives.tool import Tool, ToolContext


class ActivateSkillInput(InputSchema):
    names: list[str] = Field(description="One or more skill ids, as shown by `apropos`")


def _key(name: str) -> str:
    return name.strip().lower().replace("_", "-")


async def run_activate_skill(inp: ActivateSkillInput, ctx: ToolContext) -> ToolResult:
    from hypergolic.commands.registry import resolvable_skills, skill_activation_text
    from hypergolic.skills import activation_rows
    from hypergolic.skills.reachability import missing_ancestors, reachable

    pairs, activated = await asyncio.to_thread(
        lambda: (resolvable_skills(ctx.session), set(activation_rows.skill_ids(ctx.session.id)))
    )
    available = sorted({s.id for s, _ in reachable(pairs, activated)})
    if not inp.names:
        return ToolResult.text(
            f"Specify at least one skill. Available: {', '.join(available)}",
            is_error=True,
        )

    skills = {skill.id: skill for skill, _ in pairs}
    by_key = {_key(s): v for s, v in skills.items()}
    resolved = []
    missing = []
    for raw in inp.names:
        skill = skills.get(raw) or by_key.get(_key(raw))
        if skill is None:
            missing.append(raw)
        else:
            resolved.append(skill)
    if missing:
        label = ", ".join(f"'{m}'" for m in missing)
        return ToolResult.text(
            f"No skill {label}. Available: {', '.join(available)}",
            is_error=True,
        )

    chain = []
    queued: set[str] = set()
    active_now = set(activated)
    for skill in resolved:
        for anc_id in missing_ancestors(skill.id, pairs, active_now):
            if anc_id not in queued:
                chain.append(skills[anc_id])
                queued.add(anc_id)
                active_now.add(anc_id)
        if skill.id not in queued:
            chain.append(skill)
            queued.add(skill.id)
            active_now.add(skill.id)

    for s in chain:
        await activation_rows.record(ctx.session.id, s.id, ctx.tool_use_id)
    rendered = await asyncio.to_thread(
        lambda: "\n\n".join(skill_activation_text(s) for s in chain)
    )
    return ToolResult.text(rendered)


activate_skill_tool = Tool(
    id="activate_skill",
    name="Activate Skill",
    description="Load one or more skills' specialized context, tools, and subskills; a subskill also loads its unloaded ancestors",
    tags=["skill", "activate", "load", "context", "guidance", "specialized",
        "domain-knowledge", "how-do-i"],
    input_schema=ActivateSkillInput,
    run=run_activate_skill,
    eval_behavior=always_execute,
    approval=always("ALLOW"),
)
