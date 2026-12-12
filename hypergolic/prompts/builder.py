import asyncio
import logging
from pathlib import Path

from hypergolic.config.settings import settings
from hypergolic.git.harness_repo import harness_base_branch
from hypergolic.git.parent_land import visible_base
from hypergolic.harness.app.state import get_app, role_conclusion_schema
from hypergolic.harness.primitives.bundles import resolve_prompt
from hypergolic.harness.primitives.conclusion import describe_conclusion
from hypergolic.prompts.blocks import PromptBlock
from hypergolic.prompts.store import aload_prompt_blocks, asave_prompt_blocks
from hypergolic.sandbox.model.egress import EgressMode
from hypergolic.schemas import Session
from hypergolic.workflows.resolver import get_session_workflow, get_workflow

logger = logging.getLogger(__name__)

_BASE_MD = Path(__file__).resolve().parent.parent / "contrib" / "prompts" / "base.md"
DEFAULT_SYSTEM_PROMPT = _BASE_MD.read_text()

_CONCLUDE_INSTRUCTION = (
    "End every turn by running `conclude @- <<'EOF'` (YAML or JSON); "
    "your parent receives only what you pass"
)


def _conclude_instruction(role_id: str) -> str:
    return _CONCLUDE_INSTRUCTION + "\n" + describe_conclusion(role_conclusion_schema(role_id))


def _landing_rule(session: Session) -> str:
    base = visible_base(session) or "<your base branch>"
    target = f"`git push origin HEAD:{base}`"
    harness = harness_base_branch()
    if harness:
        target += f" in /app, `HEAD:{harness}` in /harness"
    return (
        f"- Commit your work, then land it with {target}\n"
        "- Add one `-o description=<markdown line>` per line of what changed and why\n"
        "- Never delete your branch"
    )


def _egress_summary(egress) -> str:
    if egress.mode is EgressMode.ALLOW_ALL:
        return "allow all"
    if egress.mode is EgressMode.ALLOW:
        domains = [egress.domain(h) for h in egress.hosts]
        return "limited to " + ", ".join(domains)
    return "deny all"


def _sandbox_context_lines(session: Session) -> list[str]:
    if settings.HYPERGOLIC_DANGEROUSLY_AUTO_APPROVE:
        return [
            "DANGEROUSLY_AUTO_APPROVE: no sandbox — cmd runs directly "
            "on the host; approval gates auto-approve"
        ]

    app = get_app()
    project = app.find_project(session.project_id)
    sandbox = project.resolved_sandbox if project else None
    if sandbox is None:
        return []

    multi = len(sandbox.containers) > 1
    mounted = [c.id for c in sandbox.containers if not c.skip_workspace_mount]
    noun = "containers" if multi else "container"
    lines = [
        f"Sandbox {sandbox.id}: {noun} {', '.join(sandbox.container_ids)}; "
        f"egress {_egress_summary(sandbox.egress)}"
    ]
    mounts = []
    for c in sandbox.containers:
        for m in c.host_mounts:
            if not m.is_available():
                continue
            scope = f" ({c.id})" if multi else ""
            mode = "ro" if m.read_only else "rw"
            mounts.append(f"host {m.source} {mode} {m.target}{scope}")
    if mounts:
        lines.append("Extra mounts: " + "; ".join(mounts))
    if len(mounted) > 1:
        scope = "" if len(mounted) == len(sandbox.containers) else f" ({', '.join(mounted)})"
        lines.append(f"Workspace at /app is one shared tree across containers{scope}")
    return lines


def _session_context_block(session: Session) -> PromptBlock | None:
    lines = _sandbox_context_lines(session)
    if not lines:
        return None
    return PromptBlock(source="Session context", text="# Session Context\n" + "\n".join(lines) + "\n")


def _build_workflow_prompt_blocks(session: Session) -> list[PromptBlock]:
    blocks: list[PromptBlock] = []
    app = get_app()

    wf_state = get_session_workflow(session.id)
    if wf_state is None:
        return blocks

    workflow_id, current_state_id = wf_state
    wf = get_workflow(workflow_id)
    if wf is None:
        return blocks

    wf_content = resolve_prompt(wf, app)
    if wf_content:
        blocks.append(PromptBlock(
            source=f"Workflow: {wf.name}",
            text=wf_content,
        ))

    state = None
    for s in wf.states:
        if s.id == current_state_id:
            state = s
            break

    if state is None:
        return blocks

    state_content = resolve_prompt(state, app)
    if state_content:
        blocks.append(PromptBlock(
            source=f"Workflow State: {state.name}",
            text=state_content,
        ))

    return blocks


def _build_frozen_blocks(session: Session) -> list[PromptBlock]:
    blocks: list[PromptBlock] = []
    app = get_app()

    base_prompt = app.resolve_system_prompt(DEFAULT_SYSTEM_PROMPT)
    if base_prompt is not None:
        blocks.append(PromptBlock(source="Base prompt", text=base_prompt))

    for text in app.resolve_appended_prompts():
        if text.strip():
            blocks.append(PromptBlock(source="User guidance", text=text))

    role = app.get_role(session.role)
    role_content = resolve_prompt(role, app) if role else None
    if role_content:
        blocks.append(PromptBlock(
            source=f"Role prompt ({session.role})",
            text=role_content,
        ))

    model = app.find_model(session.model)
    model_prompt = resolve_prompt(model, app) if model else None
    if model_prompt and model_prompt.strip():
        blocks.append(PromptBlock(source="Model prompt", text=model_prompt))

    project = app.find_project(session.project_id)
    if project:
        project_prompt = resolve_prompt(project, app)
        if project_prompt:
            blocks.append(PromptBlock(
                source="User-project guidance",
                text=project_prompt,
            ))

    context = _session_context_block(session)
    if context:
        blocks.append(context)

    if session.dispatch_prompt:
        text = session.dispatch_prompt
        from hypergolic.commands.registry import session_commands

        if "land" in session_commands(session):
            text = text.rstrip() + "\n" + _landing_rule(session)
        blocks.append(PromptBlock(source="Dispatch context", text=text))

    if session.is_dispatched():
        blocks.append(PromptBlock(source="Conclude instruction", text=_conclude_instruction(session.role)))

    return blocks


async def frozen_prompt_blocks(session: Session, *, persist: bool) -> list[PromptBlock]:
    stored = await aload_prompt_blocks(session.id)
    if stored is not None:
        return stored
    blocks = await asyncio.to_thread(_build_frozen_blocks, session)
    if persist:
        await asave_prompt_blocks(session.id, blocks)
    return blocks


async def live_prompt_blocks(session: Session) -> list[PromptBlock]:
    return await asyncio.to_thread(_build_workflow_prompt_blocks, session)


async def build_prompt_blocks(session: Session) -> list[PromptBlock]:
    frozen = await frozen_prompt_blocks(session, persist=False)
    return frozen + await live_prompt_blocks(session)
