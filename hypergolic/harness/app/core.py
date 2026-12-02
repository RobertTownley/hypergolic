from __future__ import annotations

import copy
import logging
from collections.abc import Callable, Iterable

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
from hypergolic.harness.primitives.approval import (
    MCPApprovalContext,
    ToolApprovalDecision,
)
from hypergolic.harness.primitives.bundles import Role, Skill, Workflow
from hypergolic.harness.primitives.tool import Tool, ToolRegistryMixin
from hypergolic.harness.project import Project

MCPApprovalPolicy = Callable[[MCPApprovalContext], ToolApprovalDecision]

logger = logging.getLogger(__name__)


class App(SystemPromptMixin, OverridesMixin, ToolRegistryMixin):
    tools: list[Tool]

    def __init__(
        self,
        truncate_token_threshold: int = DEFAULT_TRUNCATE_TOKEN_THRESHOLD,
        shape_grep_output: bool = True,
        harness_merge_gates: list[Gate] | None = None,
        max_dispatch_depth: int = 3,
        max_chain_depth: int | None = None,
        models: Iterable[Model] | None = None,
        default_model: str = DEFAULT_MODEL_KEY,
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
        self._mcp_servers: dict[str, dict[str, object]] = {}
        self.mcp_approval_policy: MCPApprovalPolicy | None = None
        self._system_prompt = _UNSET
        self._appended_prompts = []

    def find_model(self, key: str) -> Model | None:
        return self._models_by_key.get(key)

    def register_project(self, project: Project) -> None:
        self.projects.append(project)

    def register_projects(self, projects: list[Project]) -> None:
        self.projects.extend(projects)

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
