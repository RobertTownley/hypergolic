from calendar import Day
from datetime import time

from pydantic import BaseModel, ConfigDict, model_validator

from hypergolic.config.settings import Provider
from hypergolic.enums import ModelTier


class TierModel(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    provider: Provider = "anthropic"
    aws_profile: str | None = None
    aws_region: str | None = None
    max_tokens: int = 64_000
    headers: dict[str, str] | None = None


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
    ModelTier.LOW: TierModel(id="claude-haiku-4-5"),
    ModelTier.MEDIUM: TierModel(id="claude-sonnet-4-6"),
    ModelTier.HIGH: TierModel(id="claude-opus-4-8"),
    ModelTier.EXTRA_HIGH: TierModel(id="claude-fable-5"),
}
