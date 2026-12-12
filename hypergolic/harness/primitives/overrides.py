from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path
from typing import TypeVar

from hypergolic.harness.primitives.bundles import (
    Role,
    Skill,
    Workflow,
    WorkflowState,
    own_skill,
    own_workflow,
)
from hypergolic.harness.primitives.prompts import PromptLayer, PromptMixin
from hypergolic.harness.primitives.tool import Tool
from hypergolic.harness.primitives.watcher import Watcher

logger = logging.getLogger(__name__)

T = TypeVar("T", Tool, Skill, Workflow, Watcher)

_PROMPT_KEYS = ("prompt", "prompt_path", "prompt_fn")


class ScopedOverridesMixin:
    tools: list[Tool]
    skills: list[Skill]
    workflows: list[Workflow]
    watchers: list[Watcher]

    def _is_degraded(self) -> bool:
        return False

    def _scope_label(self) -> str:
        return getattr(self, "id", "app")

    def _detach_scope(self, memo: dict[int, Skill] | None = None) -> None:
        scope_memo = {} if memo is None else memo
        self.skills = [own_skill(s, scope_memo) for s in self.skills]
        self.workflows = [own_workflow(wf, scope_memo) for wf in self.workflows]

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
        for wf in self.workflows:
            add_workflow(wf)
        return out

    def _tool_lists(self) -> list[list[Tool]]:
        return [self.tools, *(c.tools for c in self._containers())]

    def _skill_lists(self) -> list[list[Skill]]:
        return [self.skills, *(c.skills for c in self._containers())]

    def _watcher_lists(self) -> list[list[Watcher]]:
        return [self.watchers]

    def _matching_skills(self, skill_id: str) -> list[Skill]:
        return [c for c in self._containers() if isinstance(c, Skill) and c.id == skill_id]

    def _matching_watchers(self, watcher_id: str) -> list[Watcher]:
        return [w for lst in self._watcher_lists() for w in lst if w.id == watcher_id]

    def get_skill(self, skill_id: str) -> Skill | None:
        matches = self._matching_skills(skill_id)
        return matches[0] if matches else None

    def get_watcher(self, watcher_id: str) -> Watcher | None:
        matches = self._matching_watchers(watcher_id)
        return matches[0] if matches else None

    @staticmethod
    def _normalize_prompt_fields(fields: Mapping[str, object]) -> tuple[Mapping[str, object], bool]:
        has_prompt = any(k in fields for k in _PROMPT_KEYS)
        if has_prompt:
            normalized = dict(fields)
            for k in _PROMPT_KEYS:
                normalized.setdefault(k, None)
            return normalized, True
        return fields, False

    @staticmethod
    def _replace_everywhere(
        lists: list[list[T]],
        item_id: str,
        fields: Mapping[str, object],
        kind: str,
        *,
        clear_layers: bool = False,
    ) -> None:
        replacements: dict[int, T] = {}
        found = False
        for lst in lists:
            for i, item in enumerate(lst):
                if item.id == item_id:
                    copied = replacements.get(id(item))
                    if copied is None:
                        copied = item.model_copy(update=fields)
                        if clear_layers and isinstance(copied, PromptMixin):
                            copied.clear_prompt_layers()
                        replacements[id(item)] = copied
                    lst[i] = copied
                    found = True
        if not found:
            raise KeyError(f"{kind} '{item_id}' is not registered")

    @staticmethod
    def _drop_everywhere(lists: list[list[T]], item_id: str, kind: str) -> None:
        found = False
        for lst in lists:
            kept = [x for x in lst if x.id != item_id]
            if len(kept) != len(lst):
                lst[:] = kept
                found = True
        if not found:
            raise KeyError(f"{kind} '{item_id}' is not registered")

    @staticmethod
    def _edit_by_id(
        target: list[T],
        additions: list[T] | None,
        removal_ids: list[str] | None,
        owner_id: str,
        kind: str,
        owner_fn: str = "modify_role",
    ) -> None:
        if removal_ids:
            present = {x.id for x in target}
            for rid in removal_ids:
                if rid not in present:
                    logger.warning("%s(%r): no %s %r to remove", owner_fn, owner_id, kind, rid)
            drop = set(removal_ids)
            target[:] = [x for x in target if x.id not in drop]
        if additions:
            existing = {x.id for x in target}
            for x in additions:
                if x.id not in existing:
                    target.append(x)
                    existing.add(x.id)

    def override_tool(self, tool_id: str, **fields: object) -> None:
        """Replace fields on a registered tool within this scope."""
        if self._is_degraded():
            logger.warning("Skipping override_tool(%r) on degraded project %r", tool_id, self._scope_label())
            return
        self._detach_scope()
        normalized, _ = self._normalize_prompt_fields(fields)
        self._replace_everywhere(self._tool_lists(), tool_id, normalized, "Tool")

    def remove_tool(self, tool_id: str) -> None:
        """Drop a tool everywhere it appears within this scope."""
        if self._is_degraded():
            logger.warning("Skipping remove_tool(%r) on degraded project %r", tool_id, self._scope_label())
            return
        self._detach_scope()
        self._drop_everywhere(self._tool_lists(), tool_id, "Tool")

    def override_skill(self, skill_id: str, **fields: object) -> None:
        """Replace fields on a registered skill within this scope."""
        if self._is_degraded():
            logger.warning("Skipping override_skill(%r) on degraded project %r", skill_id, self._scope_label())
            return
        self._detach_scope()
        normalized, clear_layers = self._normalize_prompt_fields(fields)
        self._replace_everywhere(
            self._skill_lists(), skill_id, normalized, "Skill", clear_layers=clear_layers
        )

    def remove_skill(self, skill_id: str) -> None:
        """Drop a skill everywhere it appears within this scope."""
        if self._is_degraded():
            logger.warning("Skipping remove_skill(%r) on degraded project %r", skill_id, self._scope_label())
            return
        self._detach_scope()
        self._drop_everywhere(self._skill_lists(), skill_id, "Skill")

    def modify_skill(
        self,
        skill_id: str,
        *,
        add_tools: list[Tool] | None = None,
        remove_tools: list[str] | None = None,
        add_skills: list[Skill] | None = None,
        remove_skills: list[str] | None = None,
    ) -> None:
        """Add or remove tools and subskills on a registered skill."""
        if self._is_degraded():
            logger.warning("Skipping modify_skill(%r) on degraded project %r", skill_id, self._scope_label())
            return
        self._detach_scope()
        matches = self._matching_skills(skill_id)
        if not matches:
            raise KeyError(f"Skill '{skill_id}' is not registered")
        owned_skills = [own_skill(s) for s in add_skills] if add_skills else None
        for skill in matches:
            self._edit_by_id(skill.tools, add_tools, remove_tools, skill_id, "tool", "modify_skill")
            self._edit_by_id(skill.skills, owned_skills, remove_skills, skill_id, "skill", "modify_skill")

    def append_skill_prompt(
        self,
        skill_id: str,
        path: str | Path | None = None,
        prompt: str | None = None,
    ) -> None:
        """Append guidance after a registered skill's prompt."""
        if self._is_degraded():
            logger.warning(
                "Skipping append_skill_prompt(%r) on degraded project %r", skill_id, self._scope_label()
            )
            return
        layer = PromptLayer.one_of(path, prompt)
        self._detach_scope()
        matches = self._matching_skills(skill_id)
        if not matches:
            raise KeyError(f"Skill '{skill_id}' is not registered")
        for skill in matches:
            skill._appended_prompts.append(layer)

    def prepend_skill_prompt(
        self,
        skill_id: str,
        path: str | Path | None = None,
        prompt: str | None = None,
    ) -> None:
        """Prepend guidance before a registered skill's prompt."""
        if self._is_degraded():
            logger.warning(
                "Skipping prepend_skill_prompt(%r) on degraded project %r", skill_id, self._scope_label()
            )
            return
        layer = PromptLayer.one_of(path, prompt)
        self._detach_scope()
        matches = self._matching_skills(skill_id)
        if not matches:
            raise KeyError(f"Skill '{skill_id}' is not registered")
        for skill in matches:
            skill._prepended_prompts.append(layer)

    def override_watcher(self, watcher_id: str, **fields: object) -> None:
        if self._is_degraded():
            logger.warning("Skipping override_watcher(%r) on degraded project %r", watcher_id, self._scope_label())
            return
        normalized, clear_layers = self._normalize_prompt_fields(fields)
        self._replace_everywhere(
            self._watcher_lists(), watcher_id, normalized, "Watcher", clear_layers=clear_layers
        )

    def remove_watcher(self, watcher_id: str) -> None:
        if self._is_degraded():
            logger.warning("Skipping remove_watcher(%r) on degraded project %r", watcher_id, self._scope_label())
            return
        self._drop_everywhere(self._watcher_lists(), watcher_id, "Watcher")

    def _layer_watcher_prompt(
        self,
        method: str,
        watcher_id: str,
        path: str | Path | None,
        prompt: str | None,
        *,
        prepend: bool,
    ) -> None:
        if self._is_degraded():
            logger.warning("Skipping %s(%r) on degraded project %r", method, watcher_id, self._scope_label())
            return
        layer = PromptLayer.one_of(path, prompt)
        if not self._matching_watchers(watcher_id):
            raise KeyError(f"Watcher '{watcher_id}' is not registered")
        for lst in self._watcher_lists():
            for j, w in enumerate(lst):
                if w.id == watcher_id:
                    copied = w.model_copy()
                    target = copied._prepended_prompts if prepend else copied._appended_prompts
                    target.append(layer)
                    lst[j] = copied

    def append_watcher_prompt(
        self,
        watcher_id: str,
        path: str | Path | None = None,
        prompt: str | None = None,
    ) -> None:
        self._layer_watcher_prompt("append_watcher_prompt", watcher_id, path, prompt, prepend=False)

    def prepend_watcher_prompt(
        self,
        watcher_id: str,
        path: str | Path | None = None,
        prompt: str | None = None,
    ) -> None:
        self._layer_watcher_prompt("prepend_watcher_prompt", watcher_id, path, prompt, prepend=True)
