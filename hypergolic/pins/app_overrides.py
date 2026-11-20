from __future__ import annotations

import copy
from typing import TYPE_CHECKING, cast

from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from hypergolic.harness.app.core import App


class AppOverrides(BaseModel):
    strip_history_thinking: bool | None = Field(
        default=None, description="Override App.strip_history_thinking for the session and every role",
    )
    truncate_token_threshold: int | None = Field(
        default=None, ge=1, description="Override App.truncate_token_threshold",
    )
    turn_compaction_floor_tokens: int | None = Field(
        default=None, ge=0, description="Override App.turn_compaction_floor_tokens; 0 disables",
    )
    shape_grep_output: bool | None = Field(default=None, description="Override App.shape_grep_output")

    def set_values(self) -> dict[str, object]:
        return self.model_dump(include=set(OVERRIDE_FIELDS), exclude_none=True)


OVERRIDE_FIELDS = tuple(AppOverrides.model_fields)


ROLE_PROMPTS = "role_prompts"


def overridden_app(base: "App", overrides: dict[str, object]) -> "App":
    app = copy.copy(base)
    for name, value in overrides.items():
        if name != ROLE_PROMPTS:
            setattr(app, name, value)
    role_updates: dict[str, dict[str, object]] = {r.id: {} for r in base.roles}
    if "strip_history_thinking" in overrides:
        for update in role_updates.values():
            update["strip_history_thinking"] = overrides["strip_history_thinking"]
    prompts = cast("dict[str, str]", overrides.get(ROLE_PROMPTS) or {})
    for role_id, text in prompts.items():
        if role_id in role_updates:
            role_updates[role_id].update(prompt=text, prompt_path=None, prompt_fn=None)
    if any(role_updates.values()):
        app.roles = [r.model_copy(update=role_updates[r.id]) if role_updates[r.id] else r for r in base.roles]
    return app
