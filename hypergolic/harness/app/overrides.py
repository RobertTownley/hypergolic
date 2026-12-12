"""Editing the default tool/skill/role/workflow graph without forking it."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from hypergolic.harness.primitives.bundles import (
    Role,
    Skill,
    Workflow,
    WorkflowState,
    own_skill,
    own_workflow,
)
from hypergolic.harness.primitives.overrides import ScopedOverridesMixin
from hypergolic.harness.primitives.tool import Tool
from hypergolic.harness.primitives.watcher import Watcher

if TYPE_CHECKING:
    from hypergolic.harness.project import Project


class OverridesMixin(ScopedOverridesMixin):
    tools: list[Tool]
    roles: list[Role]
    skills: list[Skill]
    workflows: list[Workflow]
    watchers: list[Watcher]
    projects: list[Project]

    def get_role(self, role_id: str) -> Role | None:
        return next((r for r in self.roles if r.id == role_id), None)

    def _require_role(self, role_id: str) -> Role:
        role = self.get_role(role_id)
        if role is None:
            raise KeyError(f"Role '{role_id}' is not registered")
        return role

    def _detach_scope(self, memo: dict[int, Skill] | None = None) -> None:
        scope_memo = {} if memo is None else memo
        super()._detach_scope(scope_memo)
        for r in self.roles:
            r.skills = [own_skill(s, scope_memo) for s in r.skills]
            r.workflows = [own_workflow(wf, scope_memo) for wf in r.workflows]
        for p in self.projects:
            p._detach_scope(scope_memo)

    def _containers(self) -> list[Skill | Role | Workflow | WorkflowState]:
        seen: set[int] = set()
        out: list[Skill | Role | Workflow | WorkflowState] = []

        def add_skill(s: Skill) -> None:
            if id(s) in seen:
                return
            seen.add(id(s))
            out.append(s)
            for child in s.skills:
                add_skill(child)

        def add_workflow(wf: Workflow) -> None:
            if id(wf) in seen:
                return
            seen.add(id(wf))
            out.append(wf)
            for s in wf.skills:
                add_skill(s)
            for st in wf.states:
                if id(st) not in seen:
                    seen.add(id(st))
                    out.append(st)
                    for s in st.skills:
                        add_skill(s)

        for s in self.skills:
            add_skill(s)
        for r in self.roles:
            out.append(r)
            for s in r.skills:
                add_skill(s)
            for wf in r.workflows:
                add_workflow(wf)
        for wf in self.workflows:
            add_workflow(wf)
        for p in self.projects:
            for s in p.skills:
                add_skill(s)
            for wf in p.workflows:
                add_workflow(wf)
        return out

    def _tool_lists(self) -> list[list[Tool]]:
        return [
            self.tools,
            *(p.tools for p in self.projects),
            *(c.tools for c in self._containers()),
        ]

    def _skill_lists(self) -> list[list[Skill]]:
        return [
            self.skills,
            *(p.skills for p in self.projects),
            *(c.skills for c in self._containers()),
        ]

    def _watcher_lists(self) -> list[list[Watcher]]:
        return [
            self.watchers,
            *(p.watchers for p in self.projects),
        ]

    def remove_skill(self, skill_id: str, *, role_id: str | None = None) -> None:
        """Drop a skill from a single role (``role_id=...``) or everywhere."""
        if role_id is not None:
            role = self._require_role(role_id)
            if skill_id not in {s.id for s in role.skills}:
                raise KeyError(f"Skill '{skill_id}' is not on role '{role_id}'")
            self.modify_role(role_id, remove_skills=[skill_id])
            return
        super().remove_skill(skill_id)

    def override_role(self, role_id: str, **fields: object) -> None:
        """Replace fields on a registered role (e.g. its prompt)."""
        normalized, clear_layers = self._normalize_prompt_fields(fields)
        for i, r in enumerate(self.roles):
            if r.id == role_id:
                updated = r.model_copy(update=normalized)
                if clear_layers:
                    updated.clear_prompt_layers()
                self.roles[i] = updated
                return
        raise KeyError(f"Role '{role_id}' is not registered")

    def append_role_prompt(
        self,
        role_id: str,
        path: str | Path | None = None,
        prompt: str | None = None,
    ) -> None:
        """Append guidance after a registered role's prompt, keeping it intact."""
        self._require_role(role_id).append_prompt(path=path, prompt=prompt)

    def prepend_role_prompt(
        self,
        role_id: str,
        path: str | Path | None = None,
        prompt: str | None = None,
    ) -> None:
        """Prepend guidance before a registered role's prompt, keeping it intact."""
        self._require_role(role_id).prepend_prompt(path=path, prompt=prompt)

    def modify_role(
        self,
        role_id: str,
        *,
        add_tools: list[Tool] | None = None,
        remove_tools: list[str] | None = None,
        add_skills: list[Skill] | None = None,
        remove_skills: list[str] | None = None,
        add_workflows: list[Workflow] | None = None,
        remove_workflows: list[str] | None = None,
        add_dispatch_targets: list[str] | None = None,
        remove_dispatch_targets: list[str] | None = None,
    ) -> None:
        """Add/remove tools, skills, workflows, or dispatch targets on a role."""
        role = self._require_role(role_id)
        self._edit_by_id(role.tools, add_tools, remove_tools, role_id, "tool")
        self._edit_by_id(role.skills, add_skills, remove_skills, role_id, "skill")
        self._edit_by_id(role.workflows, add_workflows, remove_workflows, role_id, "workflow")
        for target in add_dispatch_targets or []:
            if target not in role.dispatch_targets:
                role.dispatch_targets.append(target)
        if remove_dispatch_targets:
            role.dispatch_targets[:] = [
                t for t in role.dispatch_targets if t not in remove_dispatch_targets
            ]
