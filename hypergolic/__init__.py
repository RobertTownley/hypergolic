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
        DEFAULT_MODELS,
        WEEKDAYS,
        Model,
        Pricing,
        SsoConfig,
        WorkingHours,
    )
    from hypergolic.enums import EFFORT_LEVELS, Effort
    from hypergolic.harness.app.core import App, MCPApprovalPolicy
    from hypergolic.harness.extension import (
        Extension,
        ExtensionContext,
        ExtensionError,
        Plugin,
        PluginContext,
    )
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
    from hypergolic.harness.primitives.conclusion import (
        AwaitingReply,
        Done,
        Failure,
        Success,
        Suppressed,
        conclusion_schema,
    )
    from hypergolic.harness.primitives.flags import Flag, Positional
    from hypergolic.harness.primitives.results import (
        CommandResult,
        InputSchema,
        ToolResult,
    )
    from hypergolic.harness.primitives.tool import Tool, ToolContext
    from hypergolic.harness.primitives.tool_group import ToolGroup
    from hypergolic.harness.primitives.validation import (
        ValidationOutcome,
        ValidationResult,
    )
    from hypergolic.harness.primitives.watcher import (
        DeliveryContext,
        DeliveryDecision,
        DeliveryPolicy,
        PollResult,
        WatchContext,
        Watcher,
        WatchEvent,
    )
    from hypergolic.harness.project import Project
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
    "AwaitingReply": "hypergolic.harness.primitives.conclusion",
    "Done": "hypergolic.harness.primitives.conclusion",
    "Failure": "hypergolic.harness.primitives.conclusion",
    "Success": "hypergolic.harness.primitives.conclusion",
    "Suppressed": "hypergolic.harness.primitives.conclusion",
    "conclusion_schema": "hypergolic.harness.primitives.conclusion",
    "CommandResult": "hypergolic.harness.primitives.results",
    "InputSchema": "hypergolic.harness.primitives.results",
    "ToolResult": "hypergolic.harness.primitives.results",
    "DeliveryContext": "hypergolic.harness.primitives.watcher",
    "DeliveryDecision": "hypergolic.harness.primitives.watcher",
    "DeliveryPolicy": "hypergolic.harness.primitives.watcher",
    "PollResult": "hypergolic.harness.primitives.watcher",
    "ValidationOutcome": "hypergolic.harness.primitives.validation",
    "ValidationResult": "hypergolic.harness.primitives.validation",
    "WatchContext": "hypergolic.harness.primitives.watcher",
    "WatchEvent": "hypergolic.harness.primitives.watcher",
    "Watcher": "hypergolic.harness.primitives.watcher",
    "Tool": "hypergolic.harness.primitives.tool",
    "ToolContext": "hypergolic.harness.primitives.tool",
    "ToolGroup": "hypergolic.harness.primitives.tool_group",
    "Flag": "hypergolic.harness.primitives.flags",
    "Positional": "hypergolic.harness.primitives.flags",
    "ApprovalView": "hypergolic.tools.approval_view",
    "BadgeBlock": "hypergolic.tools.approval_view",
    "CodeBlock": "hypergolic.tools.approval_view",
    "ForEachBlock": "hypergolic.tools.approval_view",
    "MarkdownBlock": "hypergolic.tools.approval_view",
    "TextBlock": "hypergolic.tools.approval_view",
    "Project": "hypergolic.harness.project",
    "Extension": "hypergolic.harness.extension",
    "ExtensionContext": "hypergolic.harness.extension",
    "ExtensionError": "hypergolic.harness.extension",
    "Plugin": "hypergolic.harness.extension",
    "PluginContext": "hypergolic.harness.extension",
    "run_in_project_sandbox": "hypergolic.sandbox.tool.project_exec",
    "DEFAULT_MODELS": "hypergolic.config.models",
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
    "Effort": "hypergolic.enums",
    "EFFORT_LEVELS": "hypergolic.enums",
}

__all__ = [
    "DEFAULT_MODELS",
    "EFFORT_LEVELS",
    "WEEKDAYS",
    "Anthropic",
    "App",
    "ApprovalContext",
    "ApprovalView",
    "AwaitingReply",
    "BadgeBlock",
    "Bedrock",
    "BedrockConverse",
    "CodeBlock",
    "CommandResult",
    "DeliveryContext",
    "DeliveryDecision",
    "DeliveryPolicy",
    "Done",
    "Effort",
    "Extension",
    "ExtensionContext",
    "ExtensionError",
    "Failure",
    "Flag",
    "ForEachBlock",
    "Gemini",
    "InputSchema",
    "MCPApprovalContext",
    "MCPApprovalPolicy",
    "Mantle",
    "MarkdownBlock",
    "Model",
    "OutputSchema",
    "Plugin",
    "PluginContext",
    "PollResult",
    "Positional",
    "Pricing",
    "Project",
    "Provider",
    "Role",
    "Skill",
    "SsoConfig",
    "Success",
    "Suppressed",
    "TextBlock",
    "Tool",
    "ToolApprovalDecision",
    "ToolContext",
    "ToolGroup",
    "ToolResult",
    "ValidationOutcome",
    "ValidationResult",
    "WatchContext",
    "WatchEvent",
    "Watcher",
    "Workflow",
    "WorkflowState",
    "WorkingHours",
    "conclusion_schema",
    "run_in_project_sandbox",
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
