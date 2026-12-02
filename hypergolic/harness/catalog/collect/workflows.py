from __future__ import annotations

from collections.abc import Iterable

from hypergolic.harness.catalog.collect.skills import add_skills
from hypergolic.harness.catalog.collect.tools import add_tools
from hypergolic.harness.catalog.content import prompt_body, safe_prompt
from hypergolic.harness.catalog.graph import Graph
from hypergolic.harness.catalog.paths import container_path
from hypergolic.harness.catalog.schemas import BlockRef, BuildingBlock
from hypergolic.harness.primitives.bundles import Workflow, WorkflowState


def _state_section(graph: Graph, wf: Workflow, state: WorkflowState) -> str:
    lines = [f"## State: {state.name} (`{state.id}`)", ""]
    if state.prompt_path:
        lines += [f"Prompt: `{container_path(state.prompt_path)}`", ""]
    for o in state.output_schemas:
        target = f"→ `{o.next_state}`" if o.next_state else "→ end"
        approval = " (requires approval)" if o.requires_approval else ""
        lines.append(f"- outcome `{o.outcome}` {target}{approval}")
    if state.output_schemas:
        lines.append("")
    body = safe_prompt(state, graph.app, f"workflow '{wf.id}' state '{state.id}'")
    if body.strip():
        lines.append(body.rstrip())
    return "\n".join(lines).rstrip()


def add_workflow(graph: Graph, wf: Workflow, origin: str) -> None:
    if graph.has("workflow", wf.id):
        return
    ref = BlockRef(kind="workflow", id=wf.id)
    scope = f"workflow:{wf.id}"
    body = prompt_body(wf, graph.app, "workflow")
    skill_ids = add_skills(graph, wf.skills, scope)
    tool_ids = add_tools(graph, wf.tools, scope)
    sections = [body["content"].rstrip()] if body["content"].strip() else []
    for state in wf.states:
        skill_ids += add_skills(graph, state.skills, scope)
        tool_ids += add_tools(graph, state.tools, scope)
        sections.append(_state_section(graph, wf, state))
    if wf.states:
        # States make the body a composite; its lines no longer index one file.
        body.update(content="\n\n".join(sections) + "\n", language="markdown", content_is_file=False)
    graph.add(BuildingBlock(
        kind="workflow", id=wf.id, name=wf.name, description=wf.description, origin=origin,
        details={"initial state": wf.initial_state, "states": str(len(wf.states))},
        relations=[
            *graph.link(ref, "skill", "skill", skill_ids),
            *graph.link(ref, "tool", "tool", tool_ids),
        ],
        **body,
    ))


def add_workflows(graph: Graph, workflows: Iterable[Workflow], origin: str) -> list[str]:
    ids = []
    for wf in workflows:
        add_workflow(graph, wf, origin)
        ids.append(wf.id)
    return ids
