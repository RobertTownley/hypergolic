"""CLI parsing and result reporting for hg-browser."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import TextIO

from .runner import capture
from .types import (
    DEFAULT_ORIGIN,
    DEFAULT_OUT,
    DEFAULT_TIMEOUT_MS,
    IMAGE_SENTINEL,
    BrowserConfigError,
    CaptureResult,
    CaptureSpec,
    Step,
    load_json_source,
    merge_fixture,
    parse_cookie,
    parse_size,
    validate_steps,
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hg-browser",
        description=(
            "Drive a web UI in headless Chromium, replay optional API/WS fixtures, "
            "capture screenshots, and report browser diagnostics."
        ),
    )
    parser.add_argument("--url", help="Target URL to open (e.g. http://localhost:5173/)")
    parser.add_argument(
        "--static-dir",
        help="Serve a built SPA directory offline via Playwright route interception",
    )
    parser.add_argument("--origin", default=DEFAULT_ORIGIN, help=f"Origin for --static-dir (default: {DEFAULT_ORIGIN})")
    parser.add_argument("--fixture", help="JSON fixture file containing recorded api/ws traffic")
    parser.add_argument(
        "--fixture-override",
        help="JSON string, file path, or '-' (stdin) merged over --fixture",
    )
    parser.add_argument("--ws-scene", help="WebSocket scene key inside fixture['ws'] to replay")
    parser.add_argument("--ws-path", default="/ws", help="WebSocket path to intercept (default: /ws)")
    parser.add_argument("--api-prefix", default="/api/", help="API path prefix to fulfill from fixture (default: /api/)")
    parser.add_argument("--cookie", action="append", default=[], metavar="NAME=VALUE", help="Cookie to add (repeatable)")
    parser.add_argument(
        "--steps",
        action="append",
        default=[],
        help="JSON array of steps, file path, or '-' for stdin (repeatable, concatenated in order)",
    )
    parser.add_argument("--steps-file", help="Path to a JSON file containing a steps array")
    parser.add_argument("--out", default=DEFAULT_OUT, help=f"Output directory (default: {DEFAULT_OUT})")
    parser.add_argument("--size", default="1280x800", help="Viewport WxH (default: 1280x800)")
    parser.add_argument("--dpr", type=float, default=1.0, help="Device pixel ratio (default: 1)")
    parser.add_argument("--color-scheme", choices=("dark", "light"), default="dark")
    parser.add_argument("--webgl", action="store_true", help="Enable SwiftShader WebGL flags")
    parser.add_argument("--channel", help="Optional browser channel (e.g. chrome)")
    parser.add_argument("--hide-scrollbars", action="store_true")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_MS, help="Step timeout ms (default: 15000)")
    parser.add_argument("--clock", type=float, help="Fixed epoch timestamp for page.clock")
    parser.add_argument("--initial-wait", type=int, default=0, help="Wait ms after initial page load")
    parser.add_argument("--format", dest="image_format", choices=("png", "webp"), default="png")
    parser.add_argument("--attach", action=argparse.BooleanOptionalAction, default=True, help="Print HYPERGOLIC_IMAGE lines for captured shots")
    parser.add_argument("--allow-page-errors", action="store_true", help="Exit 0 even if pageerror events occurred")
    parser.add_argument("--json", dest="as_json", action="store_true", help="Emit JSON result on stdout")
    return parser


def _load_steps_sources(sources: list[str], stdin: TextIO | None) -> tuple[Step, ...]:
    combined: list[Step] = []
    for src in sources:
        parsed = load_json_source(src, stdin)
        if not isinstance(parsed, list):
            raise BrowserConfigError("steps must be a JSON array")
        combined.extend(validate_steps(parsed))
    return tuple(combined)


def build_spec_from_args(args: argparse.Namespace, stdin: TextIO | None = None) -> CaptureSpec:
    if bool(args.url) == bool(args.static_dir):
        raise BrowserConfigError("pass exactly one of --url or --static-dir")
    if args.steps and args.steps_file:
        raise BrowserConfigError("pass at most one of --steps or --steps-file")

    fixture_base = load_json_source(args.fixture, stdin) if args.fixture else None
    fixture_override = load_json_source(args.fixture_override, stdin) if args.fixture_override else None
    if fixture_base is not None and not isinstance(fixture_base, dict):
        raise BrowserConfigError("--fixture must be a JSON object")
    if fixture_override is not None and not isinstance(fixture_override, dict):
        raise BrowserConfigError("--fixture-override must be a JSON object")
    fixture = merge_fixture(fixture_base, fixture_override) if (fixture_base or fixture_override) else None

    step_sources = list(args.steps) if args.steps else ([args.steps_file] if args.steps_file else [])
    steps = _load_steps_sources(step_sources, stdin)

    return CaptureSpec(
        url=args.url,
        static_dir=Path(args.static_dir).resolve() if args.static_dir else None,
        origin=args.origin,
        fixture=fixture,
        ws_scene=args.ws_scene,
        ws_path=args.ws_path,
        api_prefix=args.api_prefix,
        cookies=tuple(parse_cookie(c) for c in args.cookie),
        steps=steps,
        out_dir=Path(args.out).resolve(),
        viewport=parse_size(args.size),
        device_scale_factor=args.dpr,
        color_scheme=args.color_scheme,
        webgl=args.webgl,
        channel=args.channel,
        hide_scrollbars=args.hide_scrollbars,
        timeout_ms=args.timeout,
        clock=args.clock,
        image_format=args.image_format,
        initial_wait_ms=args.initial_wait,
    )


def format_report(result: CaptureResult, *, attach: bool = True) -> str:
    lines: list[str] = []
    for item in result.evals:
        lines.append(f"eval {item['expr']} => {json.dumps(item['value'])}")
    for shot in result.shots:
        lines.append(f"shot: {shot}")
    if result.failure_shot:
        lines.append(f"failure shot: {result.failure_shot}")
    for err in result.page_errors:
        lines.append(f"[pageerror] {err}")
    for err in result.console_errors:
        lines.append(f"[console.error] {err}")
    for warn in result.console_warnings:
        lines.append(f"[console.warning] {warn}")
    for req in result.failed_requests:
        lines.append(f"[requestfailed] {req}")
    for key in result.unrecorded_api:
        lines.append(f"[unrecorded] {key}")
    if result.error:
        lines.append(f"error: {result.error}")
    if attach:
        for shot in result.shots:
            lines.append(f"{IMAGE_SENTINEL}{shot}")
        if result.failure_shot:
            lines.append(f"{IMAGE_SENTINEL}{result.failure_shot}")
    return ("\n".join(lines) + "\n") if lines else ""


def emit_result(
    result: CaptureResult,
    stdout: TextIO,
    *,
    as_json: bool = False,
    attach: bool = True,
    allow_page_errors: bool = False,
) -> int:
    if as_json:
        stdout.write(json.dumps(result.to_dict(), indent=2) + "\n")
        if attach:
            for shot in result.shots:
                stdout.write(f"{IMAGE_SENTINEL}{shot}\n")
            if result.failure_shot:
                stdout.write(f"{IMAGE_SENTINEL}{result.failure_shot}\n")
    else:
        stdout.write(format_report(result, attach=attach))

    failed = result.error is not None or (bool(result.page_errors) and not allow_page_errors)
    return 1 if failed else 0


def main(
    argv: list[str],
    stdin: TextIO,
    stdout: TextIO,
    stderr: TextIO,
) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        spec = build_spec_from_args(args, stdin)
    except BrowserConfigError as exc:
        stderr.write(f"hg-browser: {exc}\n")
        return 2

    try:
        result = asyncio.run(capture(spec))
    except Exception as exc:
        stderr.write(f"hg-browser: {exc}\n")
        return 1

    return emit_result(
        result,
        stdout,
        as_json=args.as_json,
        attach=args.attach,
        allow_page_errors=args.allow_page_errors,
    )
