from __future__ import annotations

import copy
import logging
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any, Literal, overload

from hypergolic.config.models import (
    DEFAULT_MODEL_KEY,
    DEFAULT_MODELS,
    DEFAULT_WORKING_HOURS_MESSAGE,
    UTILITY_MODEL_KEY,
    Model,
    SsoConfig,
    WorkingHours,
)
from hypergolic.config.settings import (
    DEFAULT_ROLE_ID,
    DEFAULT_TRUNCATE_TOKEN_THRESHOLD,
    DEFAULT_TURN_COMPACTION_FLOOR_TOKENS,
)
from hypergolic.contrib.roles.registry import ALL_CONTRIB_ROLES
from hypergolic.contrib.skills.registry import ALL_CONTRIB_SKILLS
from hypergolic.contrib.tools.registry import UNIVERSAL_TOOLS
from hypergolic.gates.model import Gate
from hypergolic.harness.app.lookup import find_skill
from hypergolic.harness.app.overrides import OverridesMixin
from hypergolic.harness.app.prompts import _UNSET, SystemPromptMixin
from hypergolic.harness.app.run import expand_paths, run_app
from hypergolic.harness.app.validation import validate_app
from hypergolic.harness.extension import ExtensionError, Plugin
from hypergolic.harness.primitives.approval import (
    MCPApprovalContext,
    MCPApprovalPolicy,
    ToolApprovalDecision,
)
from hypergolic.harness.primitives.bundles import Role, Skill, Workflow
from hypergolic.harness.primitives.tool import Tool, ToolRegistryMixin
from hypergolic.harness.primitives.watcher import (
    AfterToolHook,
    Watcher,
    WatcherRegistryMixin,
)
from hypergolic.harness.project import Project

__all__ = ["App", "MCPApprovalContext", "MCPApprovalPolicy", "ToolApprovalDecision"]

logger = logging.getLogger(__name__)


class App(SystemPromptMixin, OverridesMixin, ToolRegistryMixin, WatcherRegistryMixin):
    tools: list[Tool]
    watchers: list[Watcher]

    def __init__(
        self,
        truncate_token_threshold: int = DEFAULT_TRUNCATE_TOKEN_THRESHOLD,
        shape_grep_output: bool = True,
        harness_merge_gates: list[Gate] | None = None,
        max_dispatch_depth: int = 3,
        max_chain_depth: int | None = None,
        models: Iterable[Model] | None = None,
        default_model: str = DEFAULT_MODEL_KEY,
        default_role: str = DEFAULT_ROLE_ID,
        default_project: str | None = None,
        utility_model: str = UTILITY_MODEL_KEY,
        turn_compaction_floor_tokens: int = DEFAULT_TURN_COMPACTION_FLOOR_TOKENS,
        sso: SsoConfig | None = None,
        working_hours: Iterable[WorkingHours] | None = None,
        working_hours_message: str = DEFAULT_WORKING_HOURS_MESSAGE,
    ) -> None:
        self.truncate_token_threshold = truncate_token_threshold
        self.models: tuple[Model, ...] = tuple(models) if models is not None else DEFAULT_MODELS
        self._models_by_key = _index_models(self.models)
        self.default_model = _require_model_key(self._models_by_key, "default_model", default_model)
        self.default_role = default_role
        self.default_project = default_project
        self.utility_model = _require_model_key(self._models_by_key, "utility_model", utility_model)
        self.turn_compaction_floor_tokens = turn_compaction_floor_tokens
        self.sso = sso or SsoConfig()
        self.working_hours = tuple(working_hours) if working_hours is not None else None
        if self.working_hours is not None and (
            not self.working_hours or not all(isinstance(w, WorkingHours) for w in self.working_hours)
        ):
            raise ValueError("working_hours must be a non-empty sequence of WorkingHours")
        self.working_hours_message = working_hours_message
        # Regroup grep-style (path:lineno:text) command output by file.
        # See hypergolic.tools.grep_shaping.
        self.shape_grep_output = shape_grep_output
        # Gate pipeline for landing /harness edits; app-level only, so no
        # project can become the ungated path for editing the rules.
        self.harness_merge_gates = harness_merge_gates
        # Longest dispatch chain, counting the top-level session: 3 lets a
        # child dispatch a grandchild, and the grandchild dispatches nothing.
        self.max_dispatch_depth = max_dispatch_depth
        self.max_chain_depth = max_chain_depth if max_chain_depth is not None else 2 * max_dispatch_depth
        self.projects: list[Project] = []
        self.tools = []
        self.roles: list[Role] = []
        self.skills: list[Skill] = []
        self.workflows: list[Workflow] = []
        self.watchers = []
        self._after_tool_hooks: dict[str, list[AfterToolHook]] = {}
        self._mcp_servers: dict[str, dict[str, object]] = {}
        self.mcp_approval_policy: MCPApprovalPolicy | None = None
        self._system_prompt = _UNSET
        self._appended_prompts = []

    def find_model(self, key: str) -> Model | None:
        return self._models_by_key.get(key)

    def set_models(
        self,
        models: Iterable[Model],
        *,
        default_model: str | None = None,
        utility_model: str | None = None,
    ) -> None:
        updated = tuple(models)
        by_key = _index_models(updated)
        next_default = default_model if default_model is not None else self.default_model
        next_utility = utility_model if utility_model is not None else self.utility_model
        self.default_model = _require_model_key(by_key, "default_model", next_default)
        self.utility_model = _require_model_key(by_key, "utility_model", next_utility)
        self.models = updated
        self._models_by_key = by_key

    def register_models(
        self,
        models: Iterable[Model],
        *,
        replace: bool = False,
        default_model: str | None = None,
        utility_model: str | None = None,
    ) -> None:
        incoming = tuple(models)
        incoming_by_key = _index_models(incoming) if incoming else {}
        if replace:
            updated = [incoming_by_key.get(m.key, m) for m in self.models]
            updated.extend(m for m in incoming if m.key not in self._models_by_key)
            merged = tuple(updated)
        else:
            merged = (*self.models, *incoming)
        by_key = _index_models(merged)
        next_default = (
            _require_model_key(by_key, "default_model", default_model)
            if default_model is not None
            else self.default_model
        )
        next_utility = (
            _require_model_key(by_key, "utility_model", utility_model)
            if utility_model is not None
            else self.utility_model
        )
        self.models = merged
        self._models_by_key = by_key
        self.default_model = next_default
        self.utility_model = next_utility

    def register_model(self, model: Model, *, replace: bool = False) -> None:
        self.register_models((model,), replace=replace)

    def override_model(self, key: str, /, **fields: object) -> Model:
        existing = self.find_model(key)
        if existing is None:
            raise KeyError(f"Model '{key}' is not configured")
        if "key" in fields and fields["key"] != key:
            raise ValueError("Cannot change model key with override_model")
        base = {name: getattr(existing, name) for name in Model.model_fields}
        updated = Model.model_validate({**base, **fields})
        self.register_model(updated, replace=True)
        return updated

    def remove_model(self, key: str) -> None:
        if key not in self._models_by_key:
            raise KeyError(f"Model '{key}' is not configured")
        if len(self.models) == 1:
            raise ValueError("Cannot remove the last configured model")
        if key == self.default_model:
            raise ValueError(f"Cannot remove default_model '{key}'; change default_model first")
        if key == self.utility_model:
            raise ValueError(f"Cannot remove utility_model '{key}'; change utility_model first")
        self.models = tuple(m for m in self.models if m.key != key)
        self._models_by_key = _index_models(self.models)

    def set_default_model(self, key: str) -> None:
        self.default_model = _require_model_key(self._models_by_key, "default_model", key)

    def set_utility_model(self, key: str) -> None:
        self.utility_model = _require_model_key(self._models_by_key, "utility_model", key)

    @overload
    def use[OptsT, ExportsT](
        self,
        plugin_or_path: Plugin[OptsT, ExportsT],
        ref: str | Sequence[str] | None = "main",
        **options: object,
    ) -> ExportsT: ...

    @overload
    def use(
        self,
        plugin_or_path: str | Path,
        ref: str | Sequence[str] | None = "main",
        **options: object,
    ) -> Any: ...

    def use(
        self,
        plugin_or_path: Plugin[Any, Any] | str | Path,
        ref: str | Sequence[str] | None = "main",
        **options: object,
    ) -> Any:
        from hypergolic.harness.extension import load_plugin

        return load_plugin(self, plugin_or_path, ref, options)

    def register_project(self, project: Project) -> None:
        self.projects.append(project)

    def register_projects(self, projects: list[Project]) -> None:
        self.projects.extend(projects)

    def extend(
        self,
        path: str | Path,
        ref: str | Sequence[str] | None = "main",
        *,
        on_error: Literal["raise", "warn"] = "raise",
        project_id: str | None = None,
        **options: object,
    ) -> Project:
        from hypergolic.harness.extension import _try_git_root, load_extension

        try:
            project = load_extension(path, ref, options, app=self)
        except ExtensionError as exc:
            if on_error != "warn":
                raise
            logger.warning("Failed to load extension from %s: %s", path, exc)
            raw = Path(path).expanduser()
            repo = _try_git_root(raw)
            fallback_root = repo if repo is not None else raw
            pid = project_id or fallback_root.name or "extension"
            project = Project(
                id=pid,
                name=pid,
                description=f"Extension failed to load: {exc}",
                git_root=str(fallback_root),
            )
            project._load_error = str(exc)
        self.register_project(project)
        return project

    def register_role(self, role: Role) -> None:
        self.roles.append(_own(role))

    def register_roles(self, roles: list[Role]) -> None:
        self.roles.extend(map(_own, roles))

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
        if id not in self._mcp_servers:
            raise KeyError(f"MCP server '{id}' is not registered")
        del self._mcp_servers[id]

    def use_defaults(self) -> None:
        """Register the built-in (contrib) tools, roles, and skills as deep
        copies, so ``override_*`` / ``modify_role`` can edit this App's graph
        without mutating the shared module-level contrib objects."""

        self.register_tools([copy.deepcopy(t) for t in UNIVERSAL_TOOLS])
        self.register_roles([copy.deepcopy(r) for r in ALL_CONTRIB_ROLES])
        self.register_skills([copy.deepcopy(s) for s in ALL_CONTRIB_SKILLS])

    def find_project(self, project_id: str) -> Project | None:
        """Project by id, or ``None``. Use wherever a missing project should be
        handled gracefully (e.g. a session whose project was removed/renamed in
        ``main.py``); use :meth:`get_project` only where absence is a bug."""
        return next((p for p in self.projects if p.id == project_id), None)

    def get_project(self, project_id: str) -> Project:
        project = self.find_project(project_id)
        if project is None:
            raise KeyError(f"Project '{project_id}' is not registered")
        return project

    def get_skill(self, skill_id: str) -> Skill | None:
        return find_skill(skill_id, self)

    def _validate(self) -> list[str]:
        return validate_app(self)

    def _expand_paths(self) -> None:
        expand_paths(self)

    def __call__(self) -> None:
        run_app(self)


def _own(role: Role) -> Role:
    lists = ("skills", "tools", "workflows", "dispatch_targets")
    return role.model_copy(update={f: list(getattr(role, f)) for f in lists})


def _index_models(models: tuple[Model, ...]) -> dict[str, Model]:
    if not models:
        raise ValueError("models must be a non-empty sequence of Model")
    by_key: dict[str, Model] = {}
    for model in models:
        if not isinstance(model, Model):
            raise ValueError("models must be a non-empty sequence of Model")
        if model.key in by_key:
            raise ValueError(f"Duplicate model key '{model.key}'")
        by_key[model.key] = model
    return by_key


def _require_model_key(by_key: dict[str, Model], option: str, key: str) -> str:
    if key not in by_key:
        configured = ", ".join(by_key)
        raise ValueError(f"{option} '{key}' is not a configured model; configured: {configured}")
    return key
