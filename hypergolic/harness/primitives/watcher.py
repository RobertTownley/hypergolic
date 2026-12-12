from __future__ import annotations

import inspect
import json
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, SkipValidation, model_validator

from hypergolic.harness.primitives.prompts import PromptMixin
from hypergolic.harness.primitives.results import ToolResult
from hypergolic.harness.primitives.tool import ToolContext
from hypergolic.json_types import JsonObject
from hypergolic.schemas import Session

logger = logging.getLogger(__name__)

DeliveryDecision = Literal["wake", "stage", "drop"]
_DELIVERY_DECISIONS: frozenset[str] = frozenset({"wake", "stage", "drop"})


class WatchEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str
    title: str
    body: str
    data: SkipValidation[JsonObject | None] = None


@dataclass
class DeliveryContext:
    event: WatchEvent
    session: Session
    consecutive_auto_turns: int


DeliveryPolicy = Callable[[DeliveryContext], DeliveryDecision]


class TotalDeliveryPolicy:
    def __init__(self, decision: DeliveryDecision) -> None:
        self.decision = decision

    def __call__(self, _ctx: DeliveryContext) -> DeliveryDecision:
        return self.decision

    def __repr__(self) -> str:
        return f"always_deliver({self.decision!r})"


def always_deliver(decision: DeliveryDecision) -> DeliveryPolicy:
    return TotalDeliveryPolicy(decision)


PollStatus = Literal["noop", "emit", "complete"]


class PollResult(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")

    status: PollStatus
    events: list[WatchEvent] = Field(default_factory=list)
    state: Any = None
    next_in: timedelta | None = None

    @classmethod
    def noop(cls, *, state: Any = None, next_in: timedelta | None = None) -> PollResult:
        return cls(status="noop", state=state, next_in=next_in)

    @classmethod
    def emit(
        cls,
        *events: WatchEvent,
        state: Any = None,
        next_in: timedelta | None = None,
    ) -> PollResult:
        return cls(status="emit", events=list(events), state=state, next_in=next_in)

    @classmethod
    def complete(cls, *events: WatchEvent, state: Any = None) -> PollResult:
        return cls(status="complete", events=list(events), state=state)


@dataclass
class WatchContext:
    session: Session
    project_path: Path
    workspace_path: Path


def default_watch_key(params: Any) -> str:
    if isinstance(params, BaseModel):
        payload = params.model_dump(mode="json")
        return json.dumps(payload, sort_keys=True, separators=(",", ":"))
    if isinstance(params, Mapping):
        return json.dumps(dict(params), sort_keys=True, separators=(",", ":"))
    return str(params)


class Watcher(PromptMixin, BaseModel):
    id: str
    name: str
    description: str
    tags: list[str] = Field(default_factory=list)
    params_schema: type[BaseModel]
    state_schema: type[BaseModel] | None = None
    delivery: DeliveryDecision | DeliveryPolicy
    interval: timedelta = Field(default=timedelta(seconds=60))
    max_auto_turns: int = Field(default=3, ge=0)
    key: Callable[[Any], str] = default_watch_key
    seed: Callable[[Any, WatchContext], Awaitable[Any]] | None = None
    poll: Callable[[Any, Any, WatchContext], Awaitable[PollResult]]
    origin: str = "app"

    model_config = {"arbitrary_types_allowed": True}

    @model_validator(mode="before")
    @classmethod
    def _normalize_delivery(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        delivery = data.get("delivery")
        if isinstance(delivery, str):
            if delivery not in _DELIVERY_DECISIONS:
                raise ValueError(
                    f"Invalid delivery {delivery!r}; expected one of {sorted(_DELIVERY_DECISIONS)} or a callable"
                )
            return {**data, "delivery": always_deliver(cast(DeliveryDecision, delivery))}
        return data

    @model_validator(mode="after")
    def _validate_watcher(self) -> Watcher:
        if not inspect.iscoroutinefunction(self.poll):
            fn_name = getattr(self.poll, "__name__", "<unknown>")
            raise ValueError(
                f"Watcher '{self.id}' poll function must be async. "
                f"Change 'def {fn_name}(...)' to 'async def {fn_name}(...)'."
            )
        if self.seed is not None and not inspect.iscoroutinefunction(self.seed):
            fn_name = getattr(self.seed, "__name__", "<unknown>")
            raise ValueError(
                f"Watcher '{self.id}' seed function must be async. "
                f"Change 'def {fn_name}(...)' to 'async def {fn_name}(...)'."
            )
        if self.interval.total_seconds() <= 0:
            raise ValueError(f"Watcher '{self.id}' interval must be positive")
        return self

    @property
    def delivery_policy(self) -> DeliveryPolicy:
        if callable(self.delivery):
            return self.delivery
        return always_deliver(self.delivery)

    def source_file(self) -> Path | None:
        try:
            path = inspect.getsourcefile(self.poll)
        except TypeError:
            return None
        return Path(path) if path else None


AfterToolHook = Callable[[Any, ToolResult, ToolContext], Awaitable[None]]


class WatcherRegistryMixin:
    watchers: list[Watcher]
    _after_tool_hooks: dict[str, list[AfterToolHook]]

    def _is_degraded(self) -> bool:
        return False

    def _scope_label(self) -> str:
        return getattr(self, "id", "app")

    def register_watcher(self, watcher: Watcher) -> None:
        self.watchers.append(watcher)

    def register_watchers(self, watchers: list[Watcher]) -> None:
        self.watchers.extend(watchers)

    def after_tool(self, tool_id: str, hook: AfterToolHook) -> None:
        if self._is_degraded():
            logger.warning("Skipping after_tool(%r) on degraded project %r", tool_id, self._scope_label())
            return
        if not inspect.iscoroutinefunction(hook):
            fn_name = getattr(hook, "__name__", "<unknown>")
            raise ValueError(
                f"after_tool hook for '{tool_id}' must be async. "
                f"Change 'def {fn_name}(...)' to 'async def {fn_name}(...)'."
            )
        self._after_tool_hooks.setdefault(tool_id, []).append(hook)
