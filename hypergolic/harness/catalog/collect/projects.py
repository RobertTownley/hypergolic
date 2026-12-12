from __future__ import annotations

import logging

import yaml

from hypergolic.harness.catalog.collect.skills import add_skills
from hypergolic.harness.catalog.collect.tools import add_tools
from hypergolic.harness.catalog.collect.watchers import add_watchers
from hypergolic.harness.catalog.collect.workflows import add_workflows
from hypergolic.harness.catalog.content import generated_body, prompt_body
from hypergolic.harness.catalog.graph import Graph
from hypergolic.harness.catalog.schemas import BlockRef, BuildingBlock
from hypergolic.harness.project import Project
from hypergolic.sandbox.model.sandbox import ProjectSandbox

logger = logging.getLogger(__name__)


def add_sandbox(graph: Graph, sandbox: ProjectSandbox, project: Project) -> None:
    if graph.has("sandbox", sandbox.id):
        return
    egress = sandbox.egress.mode.value
    if sandbox.egress.hosts:
        egress += f" ({', '.join(sandbox.egress.hosts)})"
    details = {"containers": ", ".join(c.id for c in sandbox.containers), "egress": egress}
    if sandbox.command_timeout:
        details["command timeout"] = f"{sandbox.command_timeout}s"
    spec = yaml.safe_dump(sandbox.model_dump(mode="json", exclude_defaults=True), sort_keys=False, width=100)
    graph.add(BuildingBlock(
        kind="sandbox", id=sandbox.id, name=sandbox.id,
        description=f"{len(sandbox.containers)} container(s), egress {egress}",
        origin=f"project:{project.id}", details=details,
        **generated_body(spec, f"sandbox:{sandbox.id} (declared by project {project.id})", "yaml"),
    ))


def add_project(graph: Graph, project: Project) -> None:
    ref = BlockRef(kind="project", id=project.id)
    scope = f"project:{project.id}"
    relations = [
        *graph.link(ref, "skill", "skill", add_skills(graph, project.skills, scope)),
        *graph.link(ref, "tool", "tool", add_tools(graph, project.tools, scope)),
        *graph.link(ref, "watcher", "watcher", add_watchers(graph, project.watchers, scope)),
        *graph.link(ref, "workflow", "workflow", add_workflows(graph, project.workflows, scope)),
    ]
    details = {"git root": project.git_root, "land mode": project.land_mode}
    if project.extension_dir is not None:
        details["extension"] = project.extension_dir or "."
    if project.extension_sha is not None:
        details["extension sha"] = project.extension_sha[:12]
    if project.load_error is not None:
        details["load error"] = project.load_error
    try:
        sandbox = project.resolved_sandbox
    except Exception:
        logger.warning("Could not resolve sandbox for project '%s'", project.id, exc_info=True)
        sandbox = None
    if sandbox is not None:
        add_sandbox(graph, sandbox, project)
        relations += graph.link(ref, "sandbox", "sandbox", [sandbox.id])
    else:
        details["sandbox"] = "none (opted out)"
    if project.pre_commit:
        details["pre-commit"] = project.pre_commit
    graph.add(BuildingBlock(
        kind="project", id=project.id, name=project.name, description=project.description,
        details=details, relations=relations,
        **prompt_body(project, graph.app, "project"),
    ))
