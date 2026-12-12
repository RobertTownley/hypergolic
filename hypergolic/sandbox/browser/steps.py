"""Declarative Playwright step execution and screenshot writing."""

from __future__ import annotations

import importlib
import io
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

from .types import BrowserConfigError, CaptureResult, CaptureSpec, Step


def _save_screenshot_bytes(raw_png: bytes, dest: Path, fmt: str, webp_quality: int) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fmt_lower = fmt.lower()
    if fmt_lower == "png":
        dest.write_bytes(raw_png)
        return dest
    if fmt_lower == "webp":
        try:
            pil_image = importlib.import_module("PIL.Image")
        except ImportError as exc:
            raise RuntimeError("pillow is required to save .webp screenshots") from exc
        pil_image.open(io.BytesIO(raw_png)).save(dest, quality=webp_quality, method=6)
        return dest
    raise BrowserConfigError(f"unsupported image format {fmt!r}; expected 'png' or 'webp'")


def _resolve_shot_path(name: str, fmt: str, out_dir: Path) -> Path:
    candidate = Path(name)
    if candidate.is_absolute():
        return candidate
    out_root = out_dir.resolve()
    dest = (out_root / f"{name}.{fmt}").resolve()
    if not dest.is_relative_to(out_root):
        raise BrowserConfigError(f"shot name {name!r} escapes output directory {out_dir}")
    return dest


def _resolve_locator_nth(locator: Any, nth: int | None) -> Any:
    if nth is None or nth == 0:
        return locator.first
    if nth == -1:
        return locator.last
    return locator.nth(nth)


async def _run_click(page: Any, step: Step, timeout: int) -> None:
    if "click" in step:
        target = step["click"]
        if isinstance(target, list) and len(target) == 2:
            await page.mouse.click(float(target[0]), float(target[1]))
        else:
            await page.locator(str(target)).first.click(timeout=timeout)
    elif "click_text" in step:
        exact = bool(step.get("exact", False))
        loc = _resolve_locator_nth(page.get_by_text(str(step["click_text"]), exact=exact), step.get("nth"))
        await loc.click(timeout=timeout)
    elif "click_role" in step:
        role_spec = step["click_role"]
        if not isinstance(role_spec, list) or len(role_spec) != 2:
            raise BrowserConfigError("click_role requires [role, name]")
        exact = bool(step.get("exact", True))
        loc = _resolve_locator_nth(
            page.get_by_role(str(role_spec[0]), name=str(role_spec[1]), exact=exact),
            step.get("nth"),
        )
        await loc.click(timeout=timeout)
    elif "click_locator" in step:
        cfg = step["click_locator"]
        if not isinstance(cfg, dict) or "selector" not in cfg:
            raise BrowserConfigError("click_locator requires {'selector': ...}")
        kwargs: dict[str, Any] = {}
        if "has_text" in cfg:
            kwargs["has_text"] = str(cfg["has_text"])
        loc = _resolve_locator_nth(page.locator(str(cfg["selector"]), **kwargs), cfg.get("nth"))
        await loc.click(timeout=timeout)


async def _run_input(page: Any, step: Step, timeout: int) -> None:
    if "fill" in step:
        pair = step["fill"]
        if not isinstance(pair, list) or len(pair) != 2:
            raise BrowserConfigError("fill requires [selector, value]")
        await page.locator(str(pair[0])).first.fill(str(pair[1]), timeout=timeout)
    elif "fill_placeholder" in step:
        pair = step["fill_placeholder"]
        if not isinstance(pair, list) or len(pair) != 2:
            raise BrowserConfigError("fill_placeholder requires [placeholder, value]")
        await page.get_by_placeholder(str(pair[0])).first.fill(str(pair[1]), timeout=timeout)
    elif "type" in step:
        await page.keyboard.type(str(step["type"]), delay=int(step.get("delay", 30)))
    elif "press" in step:
        key = str(step["press"])
        if "hold" in step:
            await page.keyboard.down(key)
            try:
                await page.wait_for_timeout(int(step["hold"]))
            finally:
                await page.keyboard.up(key)
        else:
            await page.keyboard.press(key)


async def _run_shot(
    page: Any,
    step: Step,
    *,
    timeout: int,
    spec: CaptureSpec,
    result: CaptureResult,
) -> None:
    fmt = str(step.get("format", spec.image_format)).lower()
    dest = _resolve_shot_path(str(step["shot"]), fmt, spec.out_dir)
    selector = step.get("selector")
    if selector:
        raw_png = await page.locator(str(selector)).first.screenshot(timeout=timeout)
    else:
        raw_png = await page.screenshot(full_page=bool(step.get("full_page", False)), timeout=timeout)
    saved = _save_screenshot_bytes(
        raw_png, dest, fmt, int(step.get("quality", spec.webp_quality)),
    )
    result.shots.append(str(saved.resolve()))


async def run_step(
    page: Any,
    step: Step,
    *,
    base_url: str,
    spec: CaptureSpec,
    result: CaptureResult,
) -> None:
    timeout = int(step.get("timeout", spec.timeout_ms))
    if "goto" in step:
        target = urljoin(base_url.rstrip("/") + "/", str(step["goto"]))
        await page.goto(target, wait_until=step.get("wait_until", "load"), timeout=timeout)
    elif "wait" in step:
        await page.wait_for_timeout(int(step["wait"]))
    elif "wait_for" in step:
        await page.wait_for_function(str(step["wait_for"]), None, timeout=timeout, polling=100)
    elif "wait_selector" in step:
        await page.wait_for_selector(
            str(step["wait_selector"]),
            state=str(step.get("state", "visible")),
            timeout=timeout,
        )
    elif any(k in step for k in ("click", "click_text", "click_role", "click_locator")):
        await _run_click(page, step, timeout)
    elif any(k in step for k in ("fill", "fill_placeholder", "type", "press")):
        await _run_input(page, step, timeout)
    elif "hover" in step:
        await page.locator(str(step["hover"])).first.hover(timeout=timeout)
    elif "mouse_move" in step:
        coords = step["mouse_move"]
        if not isinstance(coords, list) or len(coords) != 2:
            raise BrowserConfigError("mouse_move requires [x, y]")
        await page.mouse.move(float(coords[0]), float(coords[1]), steps=int(step.get("steps", 8)))
    elif "scroll_to" in step:
        exact = bool(step.get("exact", True))
        await page.get_by_text(str(step["scroll_to"]), exact=exact).first.evaluate(
            "e => e.scrollIntoView({block: 'start'})",
            timeout=timeout,
        )
    elif "viewport" in step:
        dims = step["viewport"]
        if not isinstance(dims, list) or len(dims) != 2:
            raise BrowserConfigError("viewport requires [width, height]")
        await page.set_viewport_size({"width": int(dims[0]), "height": int(dims[1])})
    elif "eval" in step:
        expr = str(step["eval"])
        value = await page.evaluate(f"(async () => ({expr}))()")
        result.evals.append({"expr": expr, "value": value})
    elif "shot" in step:
        await _run_shot(page, step, timeout=timeout, spec=spec, result=result)


async def run_steps(
    page: Any,
    steps: Sequence[Step],
    *,
    base_url: str,
    spec: CaptureSpec,
    result: CaptureResult,
) -> None:
    for step in steps:
        await run_step(page, step, base_url=base_url, spec=spec, result=result)
