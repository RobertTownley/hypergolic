"""Headless Chromium driver, fixture replayer, and visual-asset capture runner."""

from .cli import build_spec_from_args, emit_result, format_report, main
from .routes import configure_routes, route_origin_for_spec
from .runner import capture, capture_with_browser, launch_browser
from .steps import run_step, run_steps
from .types import (
    DEFAULT_ORIGIN,
    DEFAULT_OUT,
    DEFAULT_TIMEOUT_MS,
    DEFAULT_VIEWPORT,
    IMAGE_SENTINEL,
    STEP_KEYS,
    WEBGL_ARGS,
    BrowserConfigError,
    CaptureResult,
    CaptureSpec,
    PageAction,
    Step,
    api_key,
    load_json_source,
    merge_fixture,
    parse_cookie,
    parse_size,
    validate_steps,
)

__all__ = [
    "DEFAULT_ORIGIN",
    "DEFAULT_OUT",
    "DEFAULT_TIMEOUT_MS",
    "DEFAULT_VIEWPORT",
    "IMAGE_SENTINEL",
    "STEP_KEYS",
    "WEBGL_ARGS",
    "BrowserConfigError",
    "CaptureResult",
    "CaptureSpec",
    "PageAction",
    "Step",
    "api_key",
    "build_spec_from_args",
    "capture",
    "capture_with_browser",
    "configure_routes",
    "emit_result",
    "format_report",
    "launch_browser",
    "load_json_source",
    "main",
    "merge_fixture",
    "parse_cookie",
    "parse_size",
    "route_origin_for_spec",
    "run_step",
    "run_steps",
    "validate_steps",
]
