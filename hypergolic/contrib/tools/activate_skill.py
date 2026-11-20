from __future__ import annotations

from pydantic import Field

from hypergolic.harness.primitives.approval import always
from hypergolic.harness.primitives.results import InputSchema, ToolResult
from hypergolic.harness.primitives.tool import Tool, ToolContext


class ActivateSkillInput(InputSchema):
    name: str = Field(description="Skill id, as shown by `apropos`")


def _key(name: str) -> str:
    return name.strip().lower().replace("_", "-")


async def run_activate_skill(inp: ActivateSkillInput, ctx: ToolContext) -> ToolResult:
    from hypergolic.commands.registry import resolvable_skills, skill_activation_text
    from hypergolic.skills import activation_rows
    from hypergolic.skills.reachability import missing_ancestors, reachable

    pairs = resolvable_skills(ctx.session)
    key = _key(inp.name)
    skills = {skill.id: skill for skill, _ in pairs}
    skill = skills.get(inp.name) or {_key(s): v for s, v in skills.items()}.get(key)
    activated = set(activation_rows.skill_ids(ctx.session.id))
    if skill is None:
        available = sorted({s.id for s, _ in reachable(pairs, activated)})
        return ToolResult.text(
            f"No skill '{inp.name}'. Available: {', '.join(available)}",
            is_error=True,
        )
    chain = [skills[m] for m in missing_ancestors(skill.id, pairs, activated)] + [skill]
    for s in chain:
        await activation_rows.record(ctx.session.id, s.id)
    return ToolResult.text("\n\n".join(skill_activation_text(s) for s in chain))


activate_skill_tool = Tool(
    id="activate_skill",
    name="Activate Skill",
    description="Load a skill's specialized context, tools, and subskills; a subskill also loads its unloaded ancestors",
    tags=["skill", "activate", "load", "context", "guidance", "specialized",
        "domain-knowledge", "how-do-i"],
    input_schema=ActivateSkillInput,
    run=run_activate_skill,
    approval=always("ALLOW"),
)
