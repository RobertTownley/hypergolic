"""Offline static serving and API/WebSocket fixture replay for Playwright."""

from __future__ import annotations

import mimetypes
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from .types import CaptureSpec, api_key


def route_origin_for_spec(spec: CaptureSpec) -> str:
    if spec.url:
        parts = urlsplit(spec.url)
        if parts.scheme and parts.netloc:
            return f"{parts.scheme}://{parts.netloc}"
    return spec.origin.rstrip("/")


def _resolve_static_file(static_root: Path, url_path: str) -> Path | None:
    decoded = unquote(url_path).lstrip("/")
    if "\x00" in decoded:
        return None
    if decoded:
        candidate = (static_root / decoded).resolve()
        if not candidate.is_relative_to(static_root):
            return None
        if candidate.is_file():
            return candidate
    index = (static_root / "index.html").resolve()
    if index.is_relative_to(static_root) and index.is_file():
        return index
    return None


def _select_ws_frames(fixture: dict[str, Any], ws_scene: str | None) -> list[str]:
    ws_map = fixture.get("ws", {})
    if not isinstance(ws_map, dict):
        return []
    if ws_scene and ws_scene in ws_map:
        return list(ws_map[ws_scene])
    if "*" in ws_map:
        return list(ws_map["*"])
    if ws_map:
        return list(next(iter(ws_map.values())))
    return []


async def configure_routes(
    context: Any,
    page: Any,
    spec: CaptureSpec,
    unrecorded: set[str],
) -> None:
    fixture = spec.fixture or {}
    api_map: dict[str, Any] = fixture.get("api", {}) if isinstance(fixture, dict) else {}
    static_root = spec.static_dir.resolve() if spec.static_dir is not None else None
    origin = route_origin_for_spec(spec)

    async def serve(route: Any, request: Any) -> None:
        path = urlsplit(request.url).path
        if path.startswith(spec.api_prefix):
            key = api_key(request.method, request.url)
            hit = api_map.get(key)
            if hit:
                await route.fulfill(
                    status=hit["status"],
                    content_type=hit.get("type", "application/json"),
                    body=hit.get("body", ""),
                )
                return
            if request.method == "GET":
                unrecorded.add(key)
            await route.fulfill(status=404 if request.method == "GET" else 204)
            return
        if static_root is None:
            await route.continue_()
            return
        file_path = _resolve_static_file(static_root, path)
        if file_path is None:
            await route.fulfill(status=404)
            return
        content_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        await route.fulfill(body=file_path.read_bytes(), content_type=content_type)

    if static_root is not None or api_map:
        await context.route(f"{origin}/**", serve)

    frames = _select_ws_frames(fixture, spec.ws_scene)
    if frames or static_root is not None:
        ws_origin = origin.replace("https://", "wss://", 1).replace("http://", "ws://", 1)

        def replay(ws: Any, payload: list[str] = frames) -> None:
            for frame in payload:
                ws.send(frame)

        await page.route_web_socket(f"{ws_origin}{spec.ws_path}", replay)
