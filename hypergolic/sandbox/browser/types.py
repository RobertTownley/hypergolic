"""Configuration types, fixtures, and input validators for headless capture."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, TextIO
from urllib.parse import urlsplit

DEFAULT_ORIGIN = "http://app.localhost"
DEFAULT_OUT = "/tmp/hg-browser-shots"
DEFAULT_VIEWPORT = (1280, 800)
DEFAULT_TIMEOUT_MS = 15_000
WEBGL_ARGS = (
    "--use-angle=swiftshader",
    "--enable-unsafe-swiftshader",
    "--ignore-gpu-blocklist",
)
IMAGE_SENTINEL = "HYPERGOLIC_IMAGE:"

STEP_KEYS = frozenset({
    "goto",
    "wait",
    "wait_for",
    "wait_selector",
    "click",
    "click_text",
    "click_role",
    "click_locator",
    "fill",
    "fill_placeholder",
    "type",
    "press",
    "hover",
    "mouse_move",
    "scroll_to",
    "viewport",
    "eval",
    "shot",
})

Step = dict[str, Any]
PageAction = Callable[[Any], Awaitable[None]]


class BrowserConfigError(ValueError):
    """Raised when CLI arguments, steps, or fixture inputs are malformed."""


@dataclass(frozen=True)
class CaptureSpec:
    url: str | None = None
    static_dir: Path | None = None
    origin: str = DEFAULT_ORIGIN
    fixture: dict[str, Any] | None = None
    ws_scene: str | None = None
    ws_path: str = "/ws"
    api_prefix: str = "/api/"
    cookies: tuple[tuple[str, str], ...] = ()
    steps: tuple[Step, ...] = ()
    out_dir: Path = field(default_factory=lambda: Path(DEFAULT_OUT))
    viewport: tuple[int, int] = DEFAULT_VIEWPORT
    device_scale_factor: float = 1.0
    color_scheme: str = "dark"
    webgl: bool = False
    channel: str | None = None
    hide_scrollbars: bool = False
    timeout_ms: int = DEFAULT_TIMEOUT_MS
    clock: int | float | None = None
    image_format: str = "png"
    webp_quality: int = 80
    initial_wait_ms: int = 0


@dataclass
class CaptureResult:
    shots: list[str] = field(default_factory=list)
    evals: list[dict[str, Any]] = field(default_factory=list)
    console_errors: list[str] = field(default_factory=list)
    console_warnings: list[str] = field(default_factory=list)
    page_errors: list[str] = field(default_factory=list)
    failed_requests: list[str] = field(default_factory=list)
    unrecorded_api: list[str] = field(default_factory=list)
    failure_shot: str | None = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None and not self.page_errors

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["ok"] = self.ok
        return payload


def parse_size(spec: str) -> tuple[int, int]:
    parts = spec.lower().split("x")
    if len(parts) != 2:
        raise BrowserConfigError(f"invalid size {spec!r}; expected WxH such as 1280x800")
    try:
        width, height = int(parts[0]), int(parts[1])
    except ValueError as exc:
        raise BrowserConfigError(f"invalid size {spec!r}; expected integer WxH") from exc
    if width <= 0 or height <= 0:
        raise BrowserConfigError(f"size must be positive, got {spec!r}")
    return width, height


def parse_cookie(spec: str) -> tuple[str, str]:
    name, sep, value = spec.partition("=")
    name = name.strip()
    if not sep or not name:
        raise BrowserConfigError(f"invalid cookie {spec!r}; expected NAME=VALUE")
    return name, value


def api_key(method: str, url: str) -> str:
    parts = urlsplit(url)
    return f"{method} {parts.path}?{parts.query}" if parts.query else f"{method} {parts.path}"


def merge_fixture(
    base: Mapping[str, Any] | None,
    override: Mapping[str, Any] | None,
) -> dict[str, Any]:
    merged: dict[str, Any] = {
        "api": dict(base.get("api") or {}) if base else {},
        "ws": {k: list(v) for k, v in (base.get("ws") or {}).items()} if base else {},
    }
    if base and "recorded_at" in base:
        merged["recorded_at"] = base["recorded_at"]
    if not override:
        return merged
    if "api" in override:
        if not isinstance(override["api"], Mapping):
            raise BrowserConfigError("fixture override 'api' must be an object")
        merged["api"].update(override["api"])
    if "ws" in override:
        if not isinstance(override["ws"], Mapping):
            raise BrowserConfigError("fixture override 'ws' must be an object")
        for scene, frames in override["ws"].items():
            if not isinstance(frames, list):
                raise BrowserConfigError(f"fixture override ws[{scene!r}] must be a list")
            merged["ws"][scene] = list(frames)
    if "recorded_at" in override:
        merged["recorded_at"] = override["recorded_at"]
    return merged


def load_json_source(raw_or_path: str, stdin: TextIO | None = None) -> Any:
    if raw_or_path in ("-", "@-"):
        if stdin is None:
            raise BrowserConfigError("stdin requested but unavailable")
        text = stdin.read()
    else:
        stripped = raw_or_path.lstrip()
        if stripped.startswith(("{", "[")):
            text = raw_or_path
        else:
            try:
                text = Path(raw_or_path).read_text(encoding="utf-8")
            except OSError as exc:
                raise BrowserConfigError(f"could not read {raw_or_path}: {exc}") from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise BrowserConfigError(f"invalid JSON: {exc}") from exc


def validate_steps(steps: Sequence[Any]) -> list[Step]:
    validated: list[Step] = []
    for idx, step in enumerate(steps):
        if not isinstance(step, dict):
            raise BrowserConfigError(f"step {idx}: expected object, got {type(step).__name__}")
        matched = [k for k in step if k in STEP_KEYS]
        if len(matched) != 1:
            raise BrowserConfigError(
                f"step {idx}: expected exactly one action key from {sorted(STEP_KEYS)}, got {sorted(step)}"
            )
        validated.append(dict(step))
    return validated
