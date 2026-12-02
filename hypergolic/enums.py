from enum import StrEnum


class SessionStatus(StrEnum):
    IDLE = "idle"
    THINKING = "thinking"
    STREAMING = "streaming"
    RETRYING = "retrying"
    TOOL_USE = "tool_use"
    TRUNCATING = "truncating"
    AWAITING_APPROVAL = "awaiting_approval"
    AWAITING_INPUT = "awaiting_input"
    ERROR = "error"
    CONCLUDED = "concluded"
    INTERRUPTED = "interrupted"


class WorkflowOutcome(StrEnum):
    SUCCESS = "success"
    FAILURE = "failure"
    SUPPRESSED = "suppressed"
