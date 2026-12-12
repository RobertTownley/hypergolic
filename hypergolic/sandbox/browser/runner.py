"""Browser lifecycle, diagnostics collection, and capture execution."""

from __future__ import annotations

import importlib
from typing import Any
from urllib.parse import urlsplit

from .routes import configure_routes
from .steps import run_steps
from .types import (
    WEBGL_ARGS,
    BrowserConfigError,
    CaptureResult,
    CaptureSpec,
    PageAction,
    validate_steps,
)


def _load_playwright() -> Any:
    try:
        return importlib.import_module("playwright.async_api")
    except ImportError as exc:
        raise RuntimeError(
            "playwright is not installed in this Python environment; "
            "add BROWSER_STEPS to the sandbox image or install playwright"
        ) from exc


def _attach_diagnostics(page: Any, result: CaptureResult) -> None:
    def on_console(msg: Any) -> None:
        if msg.type == "error":
            result.console_errors.append(msg.text)
        elif msg.type == "warning":
            result.console_warnings.append(msg.text)

    page.on("console", on_console)
    page.on("pageerror", lambda err: result.page_errors.append(str(err)))
    page.on(
        "requestfailed",
        lambda req: result.failed_requests.append(f"{req.url} {(req.failure or '')}".strip()),
    )


async def launch_browser(
    playwright: Any,
    *,
    webgl: bool = False,
    channel: str | None = None,
    hide_scrollbars: bool = False,
) -> Any:
    launch_args: list[str] = []
    if webgl:
        launch_args.extend(WEBGL_ARGS)
    if hide_scrollbars:
        launch_args.append("--hide-scrollbars")
    kwargs: dict[str, Any] = {}
    if launch_args:
        kwargs["args"] = launch_args
    if channel:
        kwargs["channel"] = channel
    return await playwright.chromium.launch(**kwargs)


async def capture_with_browser(
    browser: Any,
    spec: CaptureSpec,
    *,
    action: PageAction | None = None,
) -> CaptureResult:
    if not spec.url and spec.static_dir is None:
        raise BrowserConfigError("capture requires either url or static_dir")
    if spec.static_dir is not None and not spec.static_dir.is_dir():
        raise BrowserConfigError(f"static_dir does not exist: {spec.static_dir}")

    steps = validate_steps(spec.steps) if spec.steps else ([{"shot": "page"}] if action is None else [])
    base_url = spec.url or spec.origin
    result = CaptureResult()
    unrecorded: set[str] = set()

    context = await browser.new_context(
        viewport={"width": spec.viewport[0], "height": spec.viewport[1]},
        device_scale_factor=spec.device_scale_factor,
        color_scheme=spec.color_scheme,
    )
    try:
        if spec.cookies:
            parts = urlsplit(base_url)
            cookie_url = f"{parts.scheme}://{parts.netloc}/"
            await context.add_cookies([
                {"name": name, "value": value, "url": cookie_url}
                for name, value in spec.cookies
            ])

        page = await context.new_page()
        _attach_diagnostics(page, result)

        if spec.static_dir is not None or spec.fixture is not None:
            await configure_routes(context, page, spec, unrecorded)

        clock = spec.clock
        if clock is None and isinstance(spec.fixture, dict) and "recorded_at" in spec.fixture:
            clock = spec.fixture["recorded_at"]
        if clock is not None:
            await page.clock.set_fixed_time(clock)

        try:
            await page.goto(base_url, wait_until="load", timeout=spec.timeout_ms)
            if spec.initial_wait_ms > 0:
                await page.wait_for_timeout(spec.initial_wait_ms)
            if action is not None:
                await action(page)
            await run_steps(page, steps, base_url=base_url, spec=spec, result=result)
        except Exception as exc:
            result.error = f"{type(exc).__name__}: {exc}"
            try:
                spec.out_dir.mkdir(parents=True, exist_ok=True)
                fail_path = spec.out_dir / "failure.png"
                await page.screenshot(path=str(fail_path))
                result.failure_shot = str(fail_path.resolve())
            except Exception:
                result.failure_shot = None
    finally:
        await context.close()

    result.unrecorded_api = sorted(unrecorded)
    return result


async def capture(spec: CaptureSpec, *, action: PageAction | None = None) -> CaptureResult:
    pw = _load_playwright()
    async with pw.async_playwright() as p:
        browser = await launch_browser(
            p,
            webgl=spec.webgl,
            channel=spec.channel,
            hide_scrollbars=spec.hide_scrollbars,
        )
        try:
            return await capture_with_browser(browser, spec, action=action)
        finally:
            await browser.close()
