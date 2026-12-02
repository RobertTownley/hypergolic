# Trust-store injection must precede every other hypergolic import: urllib3 and
# botocore capture ssl.SSLContext at import time, so any module that reaches them
# before this runs would verify TLS against certifi instead of the OS store.
from hypergolic.ssl_bootstrap import ensure_truststore

ensure_truststore()

# The public API loads on first attribute access (PEP 562), so importing a small
# submodule such as ``hypergolic.enums`` does not pull in the whole app.
import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from hypergolic.config.models import (
        WEEKDAYS,
        Model,
        Pricing,
        SsoConfig,
        WorkingHours,
    )
    from hypergolic.harness.app.core import App, MCPApprovalPolicy
    from hypergolic.harness.primitives.approval import (
        ApprovalContext,
        MCPApprovalContext,
        ToolApprovalDecision,
    )
    from hypergolic.harness.primitives.bundles import (
        OutputSchema,
        Role,
        Skill,
        Workflow,
        WorkflowState,
    )
    from hypergolic.harness.primitives.results import InputSchema, ToolResult
    from hypergolic.harness.primitives.tool import Tool, ToolContext
    from hypergolic.harness.primitives.validation import (
        ValidationOutcome,
        ValidationResult,
    )
    from hypergolic.harness.project import Project
    from hypergolic.output import (
        CHAT_OUTPUT,
        EDITOR_OUTPUT,
        RESEARCH_OUTPUT,
        REVIEW_OUTPUT,
        TASK_OUTPUT,
        Outcome,
        OutputFormat,
        ui,
    )
    from hypergolic.providers import (
        Anthropic,
        Bedrock,
        BedrockConverse,
        Gemini,
        Mantle,
        Provider,
    )
    from hypergolic.sandbox.tool.project_exec import run_in_project_sandbox
    from hypergolic.tools.approval_view import (
        ApprovalView,
        BadgeBlock,
        CodeBlock,
        ForEachBlock,
        MarkdownBlock,
        TextBlock,
    )

_EXPORTS = {
    "App": "hypergolic.harness.app.core",
    "MCPApprovalPolicy": "hypergolic.harness.app.core",
    "ApprovalContext": "hypergolic.harness.primitives.approval",
    "MCPApprovalContext": "hypergolic.harness.primitives.approval",
    "ToolApprovalDecision": "hypergolic.harness.primitives.approval",
    "OutputSchema": "hypergolic.harness.primitives.bundles",
    "Role": "hypergolic.harness.primitives.bundles",
    "Skill": "hypergolic.harness.primitives.bundles",
    "Workflow": "hypergolic.harness.primitives.bundles",
    "WorkflowState": "hypergolic.harness.primitives.bundles",
    "InputSchema": "hypergolic.harness.primitives.results",
    "ToolResult": "hypergolic.harness.primitives.results",
    "ValidationOutcome": "hypergolic.harness.primitives.validation",
    "ValidationResult": "hypergolic.harness.primitives.validation",
    "Tool": "hypergolic.harness.primitives.tool",
    "ToolContext": "hypergolic.harness.primitives.tool",
    "ApprovalView": "hypergolic.tools.approval_view",
    "BadgeBlock": "hypergolic.tools.approval_view",
    "CodeBlock": "hypergolic.tools.approval_view",
    "ForEachBlock": "hypergolic.tools.approval_view",
    "MarkdownBlock": "hypergolic.tools.approval_view",
    "TextBlock": "hypergolic.tools.approval_view",
    "CHAT_OUTPUT": "hypergolic.output",
    "EDITOR_OUTPUT": "hypergolic.output",
    "Outcome": "hypergolic.output",
    "OutputFormat": "hypergolic.output",
    "RESEARCH_OUTPUT": "hypergolic.output",
    "REVIEW_OUTPUT": "hypergolic.output",
    "TASK_OUTPUT": "hypergolic.output",
    "ui": "hypergolic.output",
    "Project": "hypergolic.harness.project",
    "run_in_project_sandbox": "hypergolic.sandbox.tool.project_exec",
    "Model": "hypergolic.config.models",
    "Provider": "hypergolic.providers",
    "Anthropic": "hypergolic.providers",
    "Bedrock": "hypergolic.providers",
    "BedrockConverse": "hypergolic.providers",
    "Mantle": "hypergolic.providers",
    "Gemini": "hypergolic.providers",
    "Pricing": "hypergolic.config.models",
    "SsoConfig": "hypergolic.config.models",
    "WorkingHours": "hypergolic.config.models",
    "WEEKDAYS": "hypergolic.config.models",
}

__all__ = [
    "CHAT_OUTPUT",
    "EDITOR_OUTPUT",
    "RESEARCH_OUTPUT",
    "REVIEW_OUTPUT",
    "TASK_OUTPUT",
    "WEEKDAYS",
    "Anthropic",
    "App",
    "ApprovalContext",
    "ApprovalView",
    "BadgeBlock",
    "Bedrock",
    "BedrockConverse",
    "CodeBlock",
    "ForEachBlock",
    "Gemini",
    "InputSchema",
    "MCPApprovalContext",
    "MCPApprovalPolicy",
    "Mantle",
    "MarkdownBlock",
    "Model",
    "Outcome",
    "OutputFormat",
    "OutputSchema",
    "Pricing",
    "Project",
    "Provider",
    "Role",
    "Skill",
    "SsoConfig",
    "TextBlock",
    "Tool",
    "ToolApprovalDecision",
    "ToolContext",
    "ToolResult",
    "ValidationOutcome",
    "ValidationResult",
    "Workflow",
    "WorkflowState",
    "WorkingHours",
    "run_in_project_sandbox",
    "ui",
]



def __getattr__(name: str) -> Any:
    module = _EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module 'hypergolic' has no attribute {name!r}")
    value = getattr(importlib.import_module(module), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted([*globals(), *_EXPORTS])
