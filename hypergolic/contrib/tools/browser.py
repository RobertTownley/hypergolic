"""Factory for building project-specific headless browser capture tools.

Downstream harness authors wrap this primitive around their project's sandbox,
dev server or built SPA bundle, and recorded fixtures so agents can inspect UI
changes and generate visual assets in one command.
"""

from __future__ import annotations

import json
import shlex
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from hypergolic.harness.primitives.approval import (
    ApprovalDecision,
    ApprovalPolicy,
    always,
)
from hypergolic.harness.primitives.flags import Flag
from hypergolic.harness.primitives.results import (
    CommandExample,
    InputSchema,
    ToolResult,
)
from hypergolic.harness.primitives.tool import Tool, ToolContext
from hypergolic.sandbox.browser import (
    DEFAULT_ORIGIN,
    DEFAULT_OUT,
    DEFAULT_VIEWPORT,
    Step,
    validate_steps,
)
from hypergolic.sandbox.model.constants import PACKAGE_MOUNT
from hypergolic.sandbox.model.sandbox import ProjectSandbox
from hypergolic.sandbox.tool.project_exec import run_in_project_sandbox

DEFAULT_SANDBOX_DIR = f"{PACKAGE_MOUNT}/sandbox"


class BrowserScene(BaseModel):
    steps: list[Step]
    description: str = ""
    ws_scene: str | None = None
    fixture_override: dict[str, Any] | None = None
    viewport: tuple[int, int] | None = None
    initial_wait_ms: int | None = None


class BrowserCaptureInput(InputSchema):
    scene: Annotated[str | None, Flag("--scene", "-s")] = Field(
        default=None,
        description="Named scene to run",
    )
    url: str | None = Field(
        default=None,
        description="Override target URL, such as a running dev server",
    )
    steps: str | None = Field(
        default=None,
        description="JSON array of steps as an inline string or sandbox file path",
    )
    fixture_override: str | None = Field(
        default=None,
        description="JSON object (inline string or path) merged over the base fixture",
    )
    ws_scene: str | None = Field(
        default=None,
        description="WebSocket scene key to replay from the fixture",
    )
    cookie: str | None = Field(
        default=None,
        description="Cookie to add as NAME=VALUE",
    )
    size: str | None = Field(
        default=None,
        description="Viewport size as WxH, such as 1600x1000",
    )
    out: str | None = Field(
        default=None,
        description="Directory inside the sandbox to write screenshots to",
    )
    build: bool = Field(
        default=False,
        description="Run the configured build command before capturing",
    )
    list_scenes: bool = Field(
        default=False,
        description="List configured scene names and exit",
    )


@dataclass(frozen=True)
class _BrowserToolConfig:
    url: str | None
    static_dir: str | None
    origin: str
    fixture: str | None
    ws_path: str
    api_prefix: str
    default_steps: list[Step] | None
    viewport: tuple[int, int]
    dpr: float
    color_scheme: Literal["dark", "light"]
    webgl: bool
    hide_scrollbars: bool
    initial_wait_ms: int
    out_dir: str
    build_command: str | None
    sandbox_pkg_dir: str


def _normalize_scenes(
    scenes: Mapping[str, BrowserScene | Sequence[Step]] | None,
) -> dict[str, BrowserScene]:
    if not scenes:
        return {}
    normalized: dict[str, BrowserScene] = {}
    for name, value in scenes.items():
        if isinstance(value, BrowserScene):
            validate_steps(value.steps)
            normalized[name] = value
        else:
            normalized[name] = BrowserScene(steps=validate_steps(value))
    return normalized


def _build_guidance(
    scenes: Mapping[str, BrowserScene],
    *,
    build_command: str | None,
) -> str:
    lines = [
        "Runs headless Chromium inside the project sandbox, captures console/page errors, "
        "and attaches captured screenshots directly to the tool result.",
        "",
        "Step JSON actions: `goto`, `wait`, `wait_for`, `wait_selector`, `click`, "
        "`click_text`, `click_role`, `click_locator`, `fill`, `fill_placeholder`, "
        "`type`, `press`, `hover`, `mouse_move`, `scroll_to`, `viewport`, `eval`, `shot`.",
    ]
    if build_command:
        lines.append(f"Pass `--build` to run `{build_command}` before capturing.")
    if scenes:
        lines.append("")
        lines.append("Configured scenes:")
        for name, scene in sorted(scenes.items()):
            desc = f" — {scene.description}" if scene.description else ""
            lines.append(f"- `{name}`{desc}")
    return "\n".join(lines)


def _build_runner_command(
    cfg: _BrowserToolConfig,
    inp: BrowserCaptureInput,
    selected: BrowserScene | None,
) -> str:
    argv = ["python3", "-m", "browser"]
    target_url = inp.url or cfg.url
    if target_url:
        argv.append(f"--url={target_url}")
    elif cfg.static_dir:
        argv += [f"--static-dir={cfg.static_dir}", f"--origin={cfg.origin}"]

    has_scene_override = selected is not None and selected.fixture_override is not None
    has_fixture = bool(cfg.fixture or inp.fixture_override or has_scene_override)
    if cfg.fixture:
        argv.append(f"--fixture={cfg.fixture}")
    if inp.fixture_override:
        argv.append(f"--fixture-override={inp.fixture_override}")
    elif selected is not None and selected.fixture_override is not None:
        argv.append(f"--fixture-override={json.dumps(selected.fixture_override)}")
    if has_fixture:
        argv += [f"--ws-path={cfg.ws_path}", f"--api-prefix={cfg.api_prefix}"]

    ws_scene = inp.ws_scene or (selected.ws_scene if selected else None) or inp.scene
    if ws_scene and has_fixture:
        argv.append(f"--ws-scene={ws_scene}")

    if inp.cookie:
        argv.append(f"--cookie={inp.cookie}")

    effective_size = inp.size or (
        f"{selected.viewport[0]}x{selected.viewport[1]}"
        if selected and selected.viewport
        else f"{cfg.viewport[0]}x{cfg.viewport[1]}"
    )
    argv += [
        f"--size={effective_size}",
        f"--dpr={cfg.dpr}",
        f"--color-scheme={cfg.color_scheme}",
        f"--out={inp.out or cfg.out_dir}",
    ]
    if cfg.webgl:
        argv.append("--webgl")
    if cfg.hide_scrollbars:
        argv.append("--hide-scrollbars")

    wait_ms = (
        selected.initial_wait_ms
        if selected is not None and selected.initial_wait_ms is not None
        else cfg.initial_wait_ms
    )
    if wait_ms > 0:
        argv.append(f"--initial-wait={wait_ms}")

    if selected is not None:
        argv.append(f"--steps={json.dumps(selected.steps)}")
        if inp.steps:
            argv.append(f"--steps={inp.steps}")
    elif inp.steps:
        argv.append(f"--steps={inp.steps}")
    elif cfg.default_steps is not None:
        argv.append(f"--steps={json.dumps(cfg.default_steps)}")

    cmd = f"PYTHONPATH={shlex.quote(cfg.sandbox_pkg_dir)} {shlex.join(argv)}"
    if inp.build and cfg.build_command:
        cmd = f"{cfg.build_command} && {cmd}"
    return cmd


def make_browser_tool(
    *,
    id: str,
    name: str,
    description: str,
    sandbox: ProjectSandbox,
    container: str | None = None,
    url: str | None = None,
    static_dir: str | None = None,
    origin: str = DEFAULT_ORIGIN,
    fixture: str | None = None,
    ws_path: str = "/ws",
    api_prefix: str = "/api/",
    scenes: Mapping[str, BrowserScene | Sequence[Step]] | None = None,
    default_steps: Sequence[Step] | None = None,
    viewport: tuple[int, int] = DEFAULT_VIEWPORT,
    dpr: float = 1.0,
    color_scheme: Literal["dark", "light"] = "dark",
    webgl: bool = False,
    hide_scrollbars: bool = False,
    initial_wait_ms: int = 0,
    out_dir: str = DEFAULT_OUT,
    build_command: str | None = None,
    approval: ApprovalPolicy | ApprovalDecision = "ALLOW",
    tags: Sequence[str] = (),
    timeout: int | None = None,
    sandbox_pkg_dir: str = DEFAULT_SANDBOX_DIR,
) -> Tool:
    if bool(url) == bool(static_dir):
        raise ValueError("make_browser_tool requires exactly one of 'url' or 'static_dir'")

    scene_map = _normalize_scenes(scenes)
    cfg = _BrowserToolConfig(
        url=url,
        static_dir=static_dir,
        origin=origin,
        fixture=fixture,
        ws_path=ws_path,
        api_prefix=api_prefix,
        default_steps=validate_steps(default_steps) if default_steps else None,
        viewport=viewport,
        dpr=dpr,
        color_scheme=color_scheme,
        webgl=webgl,
        hide_scrollbars=hide_scrollbars,
        initial_wait_ms=initial_wait_ms,
        out_dir=out_dir,
        build_command=build_command,
        sandbox_pkg_dir=sandbox_pkg_dir,
    )
    policy: ApprovalPolicy = approval if callable(approval) else always(approval)

    async def run(inp: BrowserCaptureInput, ctx: ToolContext) -> ToolResult:
        if inp.list_scenes:
            if not scene_map:
                return ToolResult.text("No named scenes configured.")
            lines = [
                f"{key}: {sc.description}" if sc.description else key
                for key, sc in sorted(scene_map.items())
            ]
            return ToolResult.text("\n".join(lines))

        selected: BrowserScene | None = None
        if inp.scene is not None:
            selected = scene_map.get(inp.scene)
            if selected is None:
                available = ", ".join(sorted(scene_map)) or "(none)"
                return ToolResult.text(
                    f"Unknown scene {inp.scene!r}; available: {available}",
                    is_error=True,
                )

        if inp.build and not cfg.build_command:
            return ToolResult.text(
                f"{id}: --build was requested but no build_command is configured",
                is_error=True,
            )

        cmd = _build_runner_command(cfg, inp, selected)
        return await run_in_project_sandbox(
            ctx,
            sandbox,
            cmd,
            container=container,
            timeout=timeout,
        )

    examples: list[CommandExample] = []
    if scene_map:
        first_scene = next(iter(sorted(scene_map)))
        examples.append(
            CommandExample(command=f"{id} --scene {first_scene}", note="capture a named scene")
        )
    examples.append(
        CommandExample(
            command=f"{id} --steps '[{{\"wait\": 500}}, {{\"shot\": \"check\"}}]'",
            note="run custom steps and attach the screenshot",
        )
    )

    merged_tags = list(dict.fromkeys([
        "ui", "browser", "screenshot", "playwright", "visual", *tags,
    ]))

    return Tool(
        id=id,
        name=name,
        description=description,
        guidance=_build_guidance(scene_map, build_command=build_command),
        tags=merged_tags,
        input_schema=BrowserCaptureInput,
        run=run,
        approval=policy,
        examples=examples,
    )
