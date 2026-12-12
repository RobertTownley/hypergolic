"""The command set a session can invoke.

Capability is *pulled* from the filesystem rather than pushed as tool schemas, so
this registry has one job: enumerate every command the session could reach, so it
can be materialized into ``/tools`` and summarized in the system prompt. Nothing
here mutates mid-turn — that is the whole point. Commands from skills the session
has not "activated" are included too: activation existed only to keep a tool list
small, and there is no tool list any more.

One thing is deliberately *not* a command: the sandbox shell. It is the single
tool that ships over the wire, so a shim for it would recurse into the exec it
came from. :func:`sandbox_shell` resolves it for that path instead.
"""

from __future__ import annotations

import logging
import os
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from hypergolic.harness.app.core import App

from hypergolic.commands.argv import parser_for, usage_for
from hypergolic.commands.docs import index_line
from hypergolic.commands.tree import group_usage
from hypergolic.config.settings import settings
from hypergolic.contrib.tools.command import dangerous_command_tool
from hypergolic.contrib.tools.diff_child import build_diff_child_tool
from hypergolic.contrib.tools.dispatch import build_dispatch_tool
from hypergolic.contrib.tools.evaluate import build_evaluate_tool
from hypergolic.contrib.tools.merge_child import build_merge_child_tool
from hypergolic.dispatch.conclude import build_conclude_tool
from hypergolic.harness.app.lookup import (
    find_scoped_workflow,
    scoped_watchers,
    scoped_workflows,
    unique_workflows,
)
from hypergolic.harness.app.state import get_app, role_conclusion_schema
from hypergolic.harness.primitives.bundles import Skill, resolve_prompt
from hypergolic.harness.primitives.eval_behavior import always_execute
from hypergolic.harness.primitives.tool import Tool
from hypergolic.harness.primitives.tool_group import ToolGroup
from hypergolic.harness.project import Project
from hypergolic.mcptools.sessions import get_enabled_servers
from hypergolic.schemas import Session
from hypergolic.skills.reachability import SKILL_ORIGIN
from hypergolic.tools.activate_workflow import build_activate_workflow_command
from hypergolic.workflows.resolver import get_session_workflow
from hypergolic.workflows.tools import build_transition_tools

logger = logging.getLogger(__name__)

#: The sandbox shell: the `cmd` tool itself, not a command inside it.
SHELL_COMMAND_ID = "cmd"


class _Unset:
    pass


_UNSET = _Unset()


def _resolved(command: Tool, origin: str) -> Tool:
    """Fill in what a declaration may leave to the registry.

    A command that doesn't declare an argv parser or a usage line gets one
    inferred from its input schema, so the shim, the README, and the broker all
    read the same contract without every author having to spell it out.
    """
    update: dict[str, Any] = {}
    if command.origin != origin:
        update["origin"] = origin
    if isinstance(command, ToolGroup):
        update["usage"] = group_usage(command)
    elif not command.usage:
        update["usage"] = usage_for(command.id, command.input_schema)
    if command.parse is None and command.input_schema is not None:
        update["parse"] = parser_for(command.argv, command.input_schema)
    return command.model_copy(update=update) if update else command


def skill_guidance(skill: Skill) -> str:
    try:
        return resolve_prompt(skill, get_app()) or ""
    except Exception:
        logger.warning("Could not resolve prompt for skill '%s'", skill.id, exc_info=True)
        return ""


def skill_activation_text(skill: Skill, guidance: str | None = None) -> str:
    """What activating a skill delivers: its prompt plus an explicit index of
    the commands and subskills it brings, so depth is one `activate_skill` away.

    Nothing is hidden until activation — every command is already on PATH and
    in `apropos` — this is where they get *named* so the agent knows to look.
    """

    parts = [guidance if guidance is not None else skill_guidance(skill)]
    if skill.tools:
        lines = "\n".join(f"- {index_line(_resolved(t, f'skill:{skill.id}'))}" for t in skill.tools)
        parts.append(f"## Commands this skill provides\n{lines}")
    if skill.skills:
        subs = "\n".join(f"- {s.id} \u2014 {s.description}" for s in skill.skills)
        parts.append(f"## Subskills \u2014 `activate_skill <id>` for depth\n{subs}")
    return "\n\n".join(p for p in parts if p)


def advisory_command(skill: Skill, origin: str, guidance: str | None = None) -> Tool:
    """A skill that ships guidance but nothing to invoke.

    Presence of ``bin/<name>`` is what distinguishes invocable from advisory, so
    a prompt-only skill needs no separate mechanism: it materializes as a
    directory holding a README and no shim.
    """
    return Tool(
        id=skill.id,
        name=skill.name,
        description=skill.description or skill.name,
        tags=skill.tags,
        guidance=skill_activation_text(skill, guidance),
        origin=origin,
        run=None,
        eval_behavior=always_execute,
    )


def resolvable_skills(
    session: Session,
    *,
    wf_state: tuple[str, str] | _Unset | None = _UNSET,
) -> list[tuple[Skill, str]]:
    """Every skill the session could reach, active or not, flattened.

    A subskill nested under several parents yields one pair per parent; any
    other repeat of a skill id is dropped. Scoped deliberately: app-level
    skills, then this session's project, role, and active workflow. A skill
    another role declares is not reachable here, which is what keeps a child
    role from inheriting the generalist's integration commands.
    """

    app = get_app()
    out: list[tuple[Skill, str]] = []
    seen: set[str] = set()
    pairs: set[tuple[str, str]] = set()

    def add(skill: Skill, origin: str) -> None:
        first = skill.id not in seen
        if not first and (not origin.startswith(SKILL_ORIGIN) or (skill.id, origin) in pairs):
            return
        seen.add(skill.id)
        pairs.add((skill.id, origin))
        out.append((skill, origin))
        if first:
            for child in skill.skills:
                add(child, f"{SKILL_ORIGIN}{skill.id}")

    for skill in app.skills:
        add(skill, "app")
    project = app.find_project(session.project_id)
    if project:
        for skill in project.skills:
            add(skill, f"project:{project.id}")
    role = app.get_role(session.role)
    if role:
        for skill in role.skills:
            add(skill, f"role:{role.id}")
    active_wf = get_session_workflow(session.id) if isinstance(wf_state, _Unset) else wf_state
    if active_wf:
        workflow_id, current_state_id = active_wf
        workflow = find_scoped_workflow(
            app, project, app.get_role(session.role), workflow_id,
        )
        if workflow:
            for skill in workflow.skills:
                add(skill, f"workflow:{workflow_id}")
            for state in workflow.states:
                if state.id == current_state_id:
                    for skill in state.skills:
                        add(skill, f"workflow_state:{state.id}")
    return out


def sandbox_shell(session: Session) -> Tool | None:
    """What the wire `cmd` tool actually executes.

    - A project with an explicit :class:`ProjectSandbox` registered its own
      ``cmd`` via ``configure_sandbox``; that one wins.
    - An unconfigured project resolves to the egress-denied default sandbox.
    - A project that opted out (``configure_sandbox(None)``) has no shell, and
      neither does a session running under
      ``HYPERGOLIC_DANGEROUSLY_AUTO_APPROVE``, where there is no sandbox at all
      and the host shell takes the ``cmd`` id instead.
    """

    if settings.HYPERGOLIC_DANGEROUSLY_AUTO_APPROVE:
        return None if _commands_disabled() else dangerous_command_tool

    project = get_app().find_project(session.project_id)
    if project is None:
        return None
    declared = next((t for t in project.tools if t.id == SHELL_COMMAND_ID), None)
    if declared is not None:
        return declared
    # Built and memoized on the Project, so this is allocation-free after the
    # first turn and never touches disk on the per-turn build path.
    return project.default_cmd_tool()


def _commands_disabled() -> bool:
    return bool(os.environ.get("HYPERGOLIC_DISABLE_COMMANDS"))


def can_dispatch(app: App, session: Session) -> bool:
    """Whether *session* may start children: its role has ``dispatch_targets``,
    its dispatch depth, restarting at a conducted session, is below
    ``app.max_dispatch_depth``, and its full parent chain, conductors included,
    is below ``app.max_chain_depth``."""
    from hypergolic.sessions.operations import load_session  # cycle

    role = app.get_role(session.role)
    if role is None or not role.dispatch_targets:
        return False
    dispatch: int | None = None
    chain = 1
    node = session
    seen = {session.id}
    while (parent_id := node.parent_id) is not None and parent_id not in seen:
        if dispatch is None and not node.is_dispatched():
            dispatch = chain
        seen.add(parent_id)
        chain += 1
        try:
            node = load_session(parent_id)
        except Exception:
            break
    return (dispatch or chain) < app.max_dispatch_depth and chain < app.max_chain_depth


def _dispatch_command(
    app: App,
    session: Session,
    *,
    dispatchable: bool,
    has_shell: bool,
) -> Tool | None:
    """The ``dispatch`` command, targeting the role's ``dispatch_targets``."""
    role = app.get_role(session.role)
    if role is None or not dispatchable:
        return None
    targets = set(role.dispatch_targets)
    return build_dispatch_tool([r.id for r in app.roles if r.id in targets], has_shell)


def _evaluate_command(
    app: App,
    *,
    dispatchable: bool,
    has_shell: bool,
) -> Tool | None:
    """The ``evaluate`` command, taking any registered role, for a session that can dispatch."""
    if not dispatchable:
        return None
    return build_evaluate_tool([r.id for r in app.roles], has_shell)


def _activate_workflow_command(
    app: App,
    project: Project | None,
    session: Session,
    *,
    wf_state: tuple[str, str] | None,
) -> Tool | None:
    if wf_state is not None:
        return None
    wf_ids = [wf.id for wf in unique_workflows(
        scoped_workflows(app, project, app.get_role(session.role)),
    )]
    return build_activate_workflow_command(wf_ids) if wf_ids else None


def _add(commands: dict[str, Tool], command: Tool | None, origin: str) -> None:
    if command is None:
        return
    existing = commands.get(command.id)
    if existing is not None and existing.origin != origin and existing.run is not command.run:
        # `/tools/bin` is a flat namespace, so the loser here simply vanishes
        # from the agent's PATH. Silence would look like missing capability.
        logger.warning(
            "Tool '%s' is declared by both '%s' and '%s'; '%s' wins",
            command.id, existing.origin, origin, origin,
        )
    commands[command.id] = _resolved(command, origin)


def _add_if_new(commands: dict[str, Tool], command: Tool, origin: str) -> None:
    if command.id not in commands:
        _add(commands, command, origin)


def _add_skill_commands(
    commands: dict[str, Tool],
    session: Session,
    *,
    wf_state: tuple[str, str] | None,
) -> None:
    for skill, origin in resolvable_skills(session, wf_state=wf_state):
        for command in skill.tools:
            _add(commands, command, f"{SKILL_ORIGIN}{skill.id}")
        guidance = skill_guidance(skill)
        collision = commands.get(skill.id)
        if collision is None:
            if guidance or not skill.tools:
                commands[skill.id] = advisory_command(skill, origin, guidance)
        elif guidance and guidance not in collision.guidance:
            merged = f"{collision.guidance}\n\n{guidance}" if collision.guidance else guidance
            commands[skill.id] = collision.model_copy(update={"guidance": merged})


def _add_workflow_commands(
    commands: dict[str, Tool],
    app,
    project,
    session: Session,
    *,
    wf_state: tuple[str, str] | None,
) -> None:
    if not wf_state:
        return
    workflow_id, current_state_id = wf_state
    wf = find_scoped_workflow(app, project, app.get_role(session.role), workflow_id)
    if not wf:
        return
    for command in wf.tools:
        _add(commands, command, f"workflow:{workflow_id}")
    for state in wf.states:
        if state.id == current_state_id:
            for command in state.tools:
                _add(commands, command, f"workflow_state:{current_state_id}")


def _add_declared_commands(
    commands: dict[str, Tool],
    app,
    project,
    role,
    session: Session,
    *,
    wf_state: tuple[str, str] | None,
) -> None:
    for command in app.tools:
        _add(commands, command, "app")
    if project:
        for command in project.tools:
            _add(commands, command, "project")
    if role:
        for command in role.tools:
            _add(commands, command, "role")
    _add_skill_commands(commands, session, wf_state=wf_state)
    _add_workflow_commands(commands, app, project, session, wf_state=wf_state)


def _add_builtin_commands(
    commands: dict[str, Tool],
    app,
    project,
    role,
    session: Session,
    *,
    wf_state: tuple[str, str] | None,
) -> None:
    from hypergolic.mcptools.tool_bridge import get_mcp_tools_for_session
    from hypergolic.watchers.command import build_watch_command

    _add(commands, _activate_workflow_command(app, project, session, wf_state=wf_state), "app")
    if scoped_watchers(app, project):
        _add_if_new(commands, build_watch_command(), "app")
    dispatchable = can_dispatch(app, session)
    has_shell = (sandbox_shell(session) is not None) if dispatchable else False
    _add(
        commands,
        _dispatch_command(app, session, dispatchable=dispatchable, has_shell=has_shell),
        "role",
    )
    _add(
        commands,
        _evaluate_command(app, dispatchable=dispatchable, has_shell=has_shell),
        "role",
    )
    if role and role.dispatch_targets:
        _add(commands, build_merge_child_tool(session), "app")
        _add(commands, build_diff_child_tool(session), "app")
    enabled_servers = get_enabled_servers(session.id)
    if enabled_servers:
        for command in get_mcp_tools_for_session(enabled_servers):
            _add(commands, command, command.origin)


def _add_fallback_commands(
    commands: dict[str, Tool],
    session: Session,
    *,
    wf_state: tuple[str, str] | None,
) -> None:
    transition_commands, transition_state_id = build_transition_tools(session, wf_state=wf_state)
    transition_origin = (
        f"workflow_state:{transition_state_id}" if transition_state_id else "app"
    )
    for command in transition_commands:
        _add_if_new(commands, command, transition_origin)
    if session.is_dispatched():
        _add_if_new(commands, build_conclude_tool(role_conclusion_schema(session.role)), "app")


def session_commands(session: Session) -> dict[str, Tool]:
    """Every command the session can reach, keyed by the name the agent types.

    Ordering is deliberate: later sources overwrite earlier ones, so a role can
    replace an app-level command of the same name.
    """

    app = get_app()
    project = app.find_project(session.project_id)
    role = app.get_role(session.role)
    if role is None:
        logger.warning("Session '%s' names unknown role '%s'", session.id, session.role)

    wf_state = get_session_workflow(session.id)
    commands: dict[str, Tool] = {}
    _add_declared_commands(commands, app, project, role, session, wf_state=wf_state)
    _add_builtin_commands(commands, app, project, role, session, wf_state=wf_state)
    _add_fallback_commands(commands, session, wf_state=wf_state)

    if settings.HYPERGOLIC_DANGEROUSLY_AUTO_APPROVE or _commands_disabled():
        commands.pop("host_cmd", None)

    # The shell is the wire tool, not a command reachable from inside itself.
    commands.pop(SHELL_COMMAND_ID, None)
    return commands


def shell_capable_containers(session: Session) -> list[str]:
    """Containers the session's `cmd` may target, in declaration order."""

    app = get_app()
    project = app.find_project(session.project_id)
    sandbox = project.resolved_sandbox if project else None
    if sandbox is None:
        return []
    return list(sandbox.container_ids)
