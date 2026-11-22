from calendar import Day
from datetime import time

from pydantic import BaseModel, ConfigDict, model_validator

from hypergolic.config.settings import Provider
from hypergolic.enums import ModelTier


class Pricing(BaseModel):
    model_config = ConfigDict(frozen=True)

    input: float
    output: float
    cache_write: float
    cache_read: float


class TierModel(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    provider: Provider = "anthropic"
    aws_profile: str | None = None
    aws_region: str | None = None
    max_tokens: int = 64_000
    headers: dict[str, str] | None = None
    pricing: Pricing | None = None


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
    def _validate(self) -> "WorkingHours":
        if self.start == self.end:
            raise ValueError("WorkingHours start and end must differ")
        if self.start.tzinfo is not None or self.end.tzinfo is not None:
            raise ValueError("WorkingHours start and end must be naive local times")
        if not self.days:
            raise ValueError("WorkingHours days must not be empty")
        return self


DEFAULT_MODELS: dict[ModelTier, TierModel] = {
    ModelTier.LOW: TierModel(id="claude-haiku-5-5"),
    ModelTier.MEDIUM: TierModel(id="claude-sonnet-5-5"),
    ModelTier.HIGH: TierModel(id="claude-opus-5-5"),
    ModelTier.EXTRA_HIGH: TierModel(id="claude-fable-5-2"),
}

DEFAULT_PRICING: dict[ModelTier, Pricing] = {
    ModelTier.LOW: Pricing(input=1.0, output=5.0, cache_write=1.25, cache_read=0.10),
    ModelTier.MEDIUM: Pricing(input=3.0, output=15.0, cache_write=3.75, cache_read=0.30),
    ModelTier.HIGH: Pricing(input=5.0, output=25.0, cache_write=6.25, cache_read=0.50),
    ModelTier.EXTRA_HIGH: Pricing(input=10.0, output=50.0, cache_write=12.5, cache_read=1.0),
}
