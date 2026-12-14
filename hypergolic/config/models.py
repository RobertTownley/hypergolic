import logging
from calendar import Day
from datetime import time
from pathlib import Path

from anthropic.types import ThinkingConfigParam
from pydantic import BaseModel, ConfigDict, model_validator

from hypergolic.enums import EFFORT_LEVELS, Effort
from hypergolic.harness.app.state import get_app
from hypergolic.providers import Anthropic, BedrockConverse, Gemini, Provider

logger = logging.getLogger(__name__)

GEMINI_EFFORT_LEVELS: tuple[Effort, ...] = ("low", "medium", "high")


class Pricing(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    input: float
    output: float
    cache_write: float
    cache_read: float


class Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    key: str
    label: str
    id: str
    provider: Provider = Anthropic()
    pricing: Pricing
    max_tokens: int = 64_000
    adaptive_thinking: bool = True
    effort: Effort | None = None
    efforts: tuple[Effort, ...] | None = None
    prompt: str | None = None
    prompt_path: str | Path | None = None

    @model_validator(mode="after")
    def _validate(self) -> Model:
        if self.prompt is not None and self.prompt_path is not None:
            raise ValueError(f"Model '{self.key}': set prompt or prompt_path, not both")
        if self.effort is not None:
            supported = self.supported_efforts()
            if self.effort not in supported:
                raise ValueError(
                    f"Model '{self.key}': effort '{self.effort}' is not in efforts {supported}"
                )
        return self

    def supported_efforts(self) -> tuple[Effort, ...]:
        if self.efforts is not None:
            return self.efforts
        if not self.adaptive_thinking or isinstance(self.provider, BedrockConverse):
            return ()
        if isinstance(self.provider, Gemini) or "gemini" in self.id.lower():
            return GEMINI_EFFORT_LEVELS
        return EFFORT_LEVELS

    def adapt_effort(self, effort: Effort | None) -> Effort | None:
        if effort is None:
            return None
        supported = self.supported_efforts()
        if not supported:
            return None
        if effort in supported:
            return effort
        target_idx = EFFORT_LEVELS.index(effort)
        lower = [e for e in supported if EFFORT_LEVELS.index(e) <= target_idx]
        return lower[-1] if lower else supported[0]

    def effective_effort(self, override: Effort | None = None) -> Effort | None:
        chosen = override if override is not None else self.effort
        return self.adapt_effort(chosen)

    def thinking_config(self) -> ThinkingConfigParam | None:
        if not self.adaptive_thinking:
            return None
        return {"type": "adaptive", "display": "summarized"}

    def output_config(self, effort: Effort | None = None) -> dict[str, str] | None:
        resolved = self.effective_effort(effort)
        return {"effort": resolved} if resolved else None


class SsoConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    auto_login: bool = True
    login_timeout: int = 180
    max_login_attempts: int = 3


DEFAULT_WORKING_HOURS_MESSAGE = (
    "New session creation prohibited outside of agent working hours. Keeping blocks of time "
    "when agentic tools are unavailable can contribute to better mental models of your work, "
    "and work-life balance"
)


ALL_DAYS: frozenset[Day] = frozenset(Day)
WEEKDAYS: frozenset[Day] = frozenset({Day.MONDAY, Day.TUESDAY, Day.WEDNESDAY, Day.THURSDAY, Day.FRIDAY})


class WorkingHours(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    start: time
    end: time
    days: frozenset[Day] = ALL_DAYS

    @model_validator(mode="after")
    def _validate(self) -> WorkingHours:
        if self.start == self.end:
            raise ValueError("WorkingHours start and end must differ")
        if self.start.tzinfo is not None or self.end.tzinfo is not None:
            raise ValueError("WorkingHours start and end must be naive local times")
        if not self.days:
            raise ValueError("WorkingHours days must not be empty")
        return self


DEFAULT_MODELS: tuple[Model, ...] = (
    Model(
        key="haiku",
        label="Claude Haiku 5.5",
        id="claude-haiku-5-5",
        pricing=Pricing(input=1.0, output=5.0, cache_write=1.25, cache_read=0.10),
        adaptive_thinking=False,
    ),
    Model(
        key="sonnet",
        label="Claude Sonnet 5.5",
        id="claude-sonnet-5-5",
        pricing=Pricing(input=3.0, output=15.0, cache_write=3.75, cache_read=0.30),
    ),
    Model(
        key="opus",
        label="Claude Opus 5.5",
        id="claude-opus-5-5",
        pricing=Pricing(input=5.0, output=25.0, cache_write=6.25, cache_read=0.50),
    ),
    Model(
        key="fable",
        label="Claude Fable 5.2",
        id="claude-fable-5-2",
        pricing=Pricing(input=10.0, output=50.0, cache_write=12.5, cache_read=1.0),
    ),
)

DEFAULT_MODEL_KEY = "sonnet"
UTILITY_MODEL_KEY = "haiku"


def _app_attr[T](name: str, fallback: T) -> T:
    try:
        app = get_app()
    except RuntimeError:
        return fallback
    return getattr(app, name)


def available_models() -> tuple[Model, ...]:
    return _app_attr("models", DEFAULT_MODELS)


def find_model(key: str) -> Model | None:
    return next((m for m in available_models() if m.key == key), None)


def get_model(key: str) -> Model:
    model = find_model(key)
    if model is None:
        keys = ", ".join(m.key for m in available_models())
        raise KeyError(f"Unknown model '{key}'; configured models: {keys}")
    return model


def resolve_model(key: str) -> Model:
    model = find_model(key)
    if model is not None:
        return model
    fallback = default_model()
    logger.warning("Model '%s' is not configured; using default '%s'", key, fallback.key)
    return fallback


def default_model() -> Model:
    return get_model(_app_attr("default_model", DEFAULT_MODEL_KEY))


def utility_model() -> Model:
    return get_model(_app_attr("utility_model", UTILITY_MODEL_KEY))
