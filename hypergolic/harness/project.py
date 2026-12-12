from __future__ import annotations

import copy
import inspect
import logging
from collections.abc import Callable, Coroutine, Mapping
from typing import Any, Self

from pydantic import Field, PrivateAttr, model_validator

from hypergolic.gates.model import Gate, LandMode, OnStaleBase
from hypergolic.harness.primitives.approval import MCPApprovalPolicy
from hypergolic.harness.primitives.bundles import Skill, Workflow
from hypergolic.harness.primitives.overrides import ScopedOverridesMixin
from hypergolic.harness.primitives.prompts import PromptMixin
from hypergolic.harness.primitives.tool import Tool, ToolRegistryMixin
from hypergolic.harness.primitives.watcher import (
    AfterToolHook,
    Watcher,
    WatcherRegistryMixin,
)
from hypergolic.sandbox.model.sandbox import (
    DEFAULT_SANDBOX_ID,
    ProjectSandbox,
    default_sandbox,
)
from hypergolic.schemas import Session

logger = logging.getLogger(__name__)

SeedWorkspaceFn = Callable[[Session], Coroutine[Any, Any, None]]


class Project(ToolRegistryMixin, WatcherRegistryMixin, ScopedOverridesMixin, PromptMixin):
    id: str
    name: str
    description: str
    git_root: str
    tools: list[Tool] = Field(default_factory=list)
    skills: list[Skill] = Field(default_factory=list)
    workflows: list[Workflow] = Field(default_factory=list)
    watchers: list[Watcher] = Field(default_factory=list)
    seed_workspace: SeedWorkspaceFn | None = None
    sandbox: ProjectSandbox | None = None
    pre_commit: str | None = None
    merge_gates: list[Gate] | None = None
    mcp_approval_policy: MCPApprovalPolicy | None = None
    on_stale_base: OnStaleBase = "land"
    land_mode: LandMode = "squash"
    _sandbox_configured: bool = PrivateAttr(default=False)
    _default_sandbox: ProjectSandbox | None = PrivateAttr(default=None)
    _default_cmd_tool: Tool | None = PrivateAttr(default=None)
    _extension_dir: str | None = PrivateAttr(default=None)
    _extension_sha: str | None = PrivateAttr(default=None)
    _load_error: str | None = PrivateAttr(default=None)
    _mcp_servers: dict[str, dict[str, object]] = PrivateAttr(default_factory=dict)
    _after_tool_hooks: dict[str, list[AfterToolHook]] = PrivateAttr(default_factory=dict)

    model_config = {"arbitrary_types_allowed": True}

    @model_validator(mode="after")
    def _validate_seed_workspace_is_async(self) -> Project:
        if self.seed_workspace is not None and not inspect.iscoroutinefunction(self.seed_workspace):
            fn_name = getattr(self.seed_workspace, "__name__", "<unknown>")
            raise ValueError(
                f"Project '{self.id}' seed_workspace must be async. "
                f"Change 'def {fn_name}(...)' to 'async def {fn_name}(...)'."
            )
        return self

    def model_copy(
        self,
        *,
        update: Mapping[str, Any] | None = None,
        deep: bool = False,
    ) -> Self:
        copied = super().model_copy(update=update, deep=deep)
        copied._mcp_servers = dict(self._mcp_servers)
        copied._after_tool_hooks = {k: list(v) for k, v in self._after_tool_hooks.items()}
        copied._extension_dir = self._extension_dir
        copied._extension_sha = self._extension_sha
        copied._load_error = self._load_error
        return copied

    def _is_degraded(self) -> bool:
        return self._load_error is not None

    @property
    def extension_dir(self) -> str | None:
        return self._extension_dir

    @property
    def extension_sha(self) -> str | None:
        return self._extension_sha

    @property
    def load_error(self) -> str | None:
        return self._load_error

    @property
    def path(self) -> str:
        """Filesystem root of the project's git repo (alias for ``git_root``)."""
        return self.git_root

    def register_skill(self, skill: Skill) -> None:
        self.skills.append(skill)

    def register_skills(self, skills: list[Skill]) -> None:
        self.skills.extend(skills)

    def register_workflow(self, workflow: Workflow) -> None:
        self.workflows.append(workflow)

    def register_workflows(self, workflows: list[Workflow]) -> None:
        self.workflows.extend(workflows)

    def register_mcp_server(self, id: str, **kwargs: object) -> None:
        self._mcp_servers[id] = kwargs

    def remove_mcp_server(self, id: str) -> None:
        if self._is_degraded():
            logger.warning("Skipping remove_mcp_server(%r) on degraded project %r", id, self.id)
            return
        if id not in self._mcp_servers:
            raise KeyError(f"MCP server '{id}' is not registered on project '{self.id}'")
        del self._mcp_servers[id]

    def _apply_sandbox(self, sandbox: ProjectSandbox | None) -> None:
        if sandbox is not None and sandbox.id == DEFAULT_SANDBOX_ID:
            raise ValueError(
                f"Sandbox id {DEFAULT_SANDBOX_ID!r} is reserved for the built-in "
                "default sandbox; give your project's sandbox a unique id"
            )
        self.tools = [t for t in self.tools if t.id != "cmd"]
        self.sandbox = sandbox
        self._sandbox_configured = True
        self._default_sandbox = None
        self._default_cmd_tool = None
        if sandbox is None:
            return
        from hypergolic.sandbox.tool import make_project_sandbox_tool

        self.register_tool(make_project_sandbox_tool(sandbox))

    def configure_sandbox(self, sandbox: ProjectSandbox | None) -> None:
        """Attach a sandbox to this project (or opt out with ``None``)."""
        if self._sandbox_configured:
            raise ValueError(f"Project '{self.id}' already has a sandbox configured")
        self._apply_sandbox(sandbox)

    def replace_sandbox(self, sandbox: ProjectSandbox | None) -> None:
        """Replace this project's sandbox (or opt out with ``None``) and update ``cmd``."""
        if self._is_degraded():
            logger.warning("Skipping replace_sandbox on degraded project %r", self.id)
            return
        self._apply_sandbox(sandbox)

    def modify_sandbox(
        self,
        mutator: Callable[[ProjectSandbox], ProjectSandbox | None],
    ) -> ProjectSandbox | None:
        """Mutate a copy of this project's resolved sandbox and replace it."""
        if self._is_degraded():
            logger.warning("Skipping modify_sandbox on degraded project %r", self.id)
            return None
        current = self.resolved_sandbox
        if current is None:
            raise ValueError(f"Project '{self.id}' opted out of a sandbox; call replace_sandbox first")
        working = copy.deepcopy(current)
        if working.id == DEFAULT_SANDBOX_ID:
            working.id = f"{self.id}-sandbox"
        updated = mutator(working)
        final = updated if updated is not None else working
        self._apply_sandbox(final)
        return final

    @property
    def resolved_sandbox(self) -> ProjectSandbox | None:
        """The sandbox the agent actually runs in for this project."""
        if self._sandbox_configured:
            return self.sandbox
        if self._default_sandbox is None:
            self._default_sandbox = default_sandbox()
        return self._default_sandbox

    def default_cmd_tool(self) -> Tool | None:
        """The ``cmd`` tool for an unconfigured project's default sandbox."""
        if self._sandbox_configured:
            return None
        if self._default_cmd_tool is None:
            sandbox = self.resolved_sandbox
            assert sandbox is not None
            from hypergolic.sandbox.tool import make_project_sandbox_tool

            self._default_cmd_tool = make_project_sandbox_tool(sandbox)
        return self._default_cmd_tool
