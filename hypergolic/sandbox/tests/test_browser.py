"""Unit tests for hypergolic.sandbox.browser."""

from __future__ import annotations

import io
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from PIL import Image

from hypergolic.sandbox import browser as br
from hypergolic.sandbox.browser.cli import _build_parser


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), (10, 200, 150)).save(buf, format="PNG")
    return buf.getvalue()


def _mock_page(png: bytes) -> tuple[MagicMock, MagicMock, MagicMock]:
    locator = MagicMock()
    locator.first = locator
    locator.last = locator
    locator.nth.return_value = locator
    locator.click = AsyncMock()
    locator.fill = AsyncMock()
    locator.hover = AsyncMock()
    locator.evaluate = AsyncMock()
    locator.screenshot = AsyncMock(return_value=png)

    page = MagicMock()
    page.on = MagicMock()
    page.goto = AsyncMock()
    page.wait_for_timeout = AsyncMock()
    page.wait_for_function = AsyncMock()
    page.wait_for_selector = AsyncMock()
    page.screenshot = AsyncMock(return_value=png)
    page.evaluate = AsyncMock(return_value={"count": 3})
    page.set_viewport_size = AsyncMock()
    page.locator = MagicMock(return_value=locator)
    page.get_by_text = MagicMock(return_value=locator)
    page.get_by_role = MagicMock(return_value=locator)
    page.get_by_placeholder = MagicMock(return_value=locator)
    page.keyboard = MagicMock(press=AsyncMock(), type=AsyncMock(), down=AsyncMock(), up=AsyncMock())
    page.mouse = MagicMock(click=AsyncMock(), move=AsyncMock())
    page.clock = MagicMock(set_fixed_time=AsyncMock())
    page.route_web_socket = AsyncMock()

    context = MagicMock()
    context.add_cookies = AsyncMock()
    context.route = AsyncMock()
    context.new_page = AsyncMock(return_value=page)
    context.close = AsyncMock()

    browser = MagicMock()
    browser.new_context = AsyncMock(return_value=context)
    return browser, context, page


def test_parse_size_and_cookie():
    assert br.parse_size("1600x1000") == (1600, 1000)
    assert br.parse_size("800X600") == (800, 600)
    with pytest.raises(br.BrowserConfigError):
        br.parse_size("bad")
    with pytest.raises(br.BrowserConfigError):
        br.parse_size("0x100")

    assert br.parse_cookie("h_token=abc=123") == ("h_token", "abc=123")
    with pytest.raises(br.BrowserConfigError):
        br.parse_cookie("no_equals")
    with pytest.raises(br.BrowserConfigError):
        br.parse_cookie("=missing_name")


def test_api_key_and_merge_fixture():
    assert br.api_key("GET", "http://x/api/items?a=1&b=2") == "GET /api/items?a=1&b=2"
    assert br.api_key("POST", "http://x/api/items") == "POST /api/items"

    base = {
        "recorded_at": 1000,
        "api": {"GET /api/a": {"status": 200, "body": "a"}},
        "ws": {"session": ["frame1"]},
    }
    override = {
        "api": {"GET /api/b": {"status": 200, "body": "b"}},
        "ws": {"custom": ["frame2"]},
    }
    merged = br.merge_fixture(base, override)
    assert merged["recorded_at"] == 1000
    assert set(merged["api"]) == {"GET /api/a", "GET /api/b"}
    assert merged["ws"] == {"session": ["frame1"], "custom": ["frame2"]}
    assert set(base["api"]) == {"GET /api/a"}

    null_merged = br.merge_fixture({"api": None, "ws": None}, None)
    assert null_merged == {"api": {}, "ws": {}}


def test_validate_steps_checks_shape():
    steps = br.validate_steps([{"wait": 100}, {"click_text": "Open", "exact": False}, {"shot": "s"}])
    assert len(steps) == 3

    with pytest.raises(br.BrowserConfigError, match="expected object"):
        br.validate_steps(["not-a-dict"])

    with pytest.raises(br.BrowserConfigError, match="exactly one action key"):
        br.validate_steps([{"unknown": 1}])

    with pytest.raises(br.BrowserConfigError, match="exactly one action key"):
        br.validate_steps([{"wait": 10, "shot": "x"}])


def test_build_spec_from_args_concatenates_repeatable_steps(tmp_path):
    static = tmp_path / "dist"
    static.mkdir()
    fixture_file = tmp_path / "fix.json"
    fixture_file.write_text(json.dumps({"api": {"GET /api/x": {"status": 200, "body": "{}"}}}))

    args = _build_parser().parse_args([
        "--static-dir", str(static),
        "--fixture", str(fixture_file),
        "--fixture-override", '{"api": {"GET /api/y": {"status": 200, "body": "[]"}}}',
        "--steps", '[{"wait": 50}]',
        "--steps", '[{"shot": "home"}]',
        "--cookie", "h_token=tok",
        "--size", "1440x900",
        "--dpr", "2",
        "--out", str(tmp_path / "shots"),
    ])
    spec = br.build_spec_from_args(args, io.StringIO(""))
    assert spec.static_dir == static.resolve()
    assert spec.viewport == (1440, 900)
    assert spec.device_scale_factor == 2.0
    assert spec.cookies == (("h_token", "tok"),)
    assert spec.fixture is not None
    assert set(spec.fixture["api"]) == {"GET /api/x", "GET /api/y"}
    assert list(spec.steps) == [{"wait": 50}, {"shot": "home"}]


def test_format_report_emits_sentinel_at_column_zero():
    res = br.CaptureResult(
        shots=["/tmp/a.png"],
        evals=[{"expr": "1+1", "value": 2}],
        console_errors=["boom"],
        unrecorded_api=["GET /api/missing"],
    )
    text = br.format_report(res, attach=True)
    lines = text.splitlines()
    assert "eval 1+1 => 2" in lines
    assert "shot: /tmp/a.png" in lines
    assert "[console.error] boom" in lines
    assert "[unrecorded] GET /api/missing" in lines
    assert f"{br.IMAGE_SENTINEL}/tmp/a.png" in lines

    no_attach = br.format_report(res, attach=False)
    assert br.IMAGE_SENTINEL not in no_attach


async def test_capture_with_browser_executes_steps_clock_and_formats(tmp_path):
    png = _png_bytes()
    browser, context, page = _mock_page(png)

    spec = br.CaptureSpec(
        url="http://localhost:5173/",
        fixture={"recorded_at": 1700000000, "api": {}, "ws": {}},
        cookies=(("h_token", "secret"),),
        steps=(
            {"wait": 50},
            {"click_text": "Open"},
            {"click_role": ["tab", "Diff"]},
            {"fill_placeholder": ["Search", "abc"]},
            {"press": "ArrowRight"},
            {"scroll_to": "deploy_approval", "timeout": 4200},
            {"eval": "state()"},
            {"shot": "one"},
            {"shot": "two", "format": "webp"},
        ),
        out_dir=tmp_path,
        viewport=(1600, 1000),
    )
    result = await br.capture_with_browser(browser, spec)

    assert result.ok
    assert len(result.shots) == 2
    assert (tmp_path / "one.png").is_file()
    assert (tmp_path / "two.webp").is_file()
    assert result.evals == [{"expr": "state()", "value": {"count": 3}}]
    context.add_cookies.assert_awaited_once()
    page.clock.set_fixed_time.assert_awaited_once_with(1700000000)
    page.get_by_text("deploy_approval", exact=True).first.evaluate.assert_awaited_once_with(
        "e => e.scrollIntoView({block: 'start'})",
        timeout=4200,
    )


async def test_capture_records_failure_shot_and_releases_held_key(tmp_path):
    png = _png_bytes()
    browser, _context, page = _mock_page(png)
    page.wait_for_timeout = AsyncMock(side_effect=RuntimeError("interrupted"))

    async def write_fail(**kwargs):
        Path(kwargs["path"]).write_bytes(png)

    page.screenshot = AsyncMock(side_effect=write_fail)

    spec = br.CaptureSpec(
        url="http://localhost:5173/",
        steps=({"press": "KeyW", "hold": 500},),
        out_dir=tmp_path,
    )
    result = await br.capture_with_browser(browser, spec)

    assert not result.ok
    assert result.error is not None and "interrupted" in result.error
    assert result.failure_shot == str((tmp_path / "failure.png").resolve())
    assert (tmp_path / "failure.png").is_file()
    page.keyboard.down.assert_awaited_once_with("KeyW")
    page.keyboard.up.assert_awaited_once_with("KeyW")


async def test_relative_shot_traversal_is_rejected(tmp_path):
    browser, _context, _page = _mock_page(_png_bytes())
    spec = br.CaptureSpec(
        url="http://localhost:5173/",
        steps=({"shot": "../../escape"},),
        out_dir=tmp_path / "shots",
    )
    result = await br.capture_with_browser(browser, spec)
    assert not result.ok
    assert result.error is not None and "escapes output directory" in result.error
    assert not (tmp_path / "escape.png").exists()


async def test_configure_routes_offline_static_traversal_spa_api_and_ws(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("top-secret")
    static = tmp_path / "dist"
    static.mkdir()
    (static / "index.html").write_bytes(b"<html>spa</html>")
    (static / "app.js").write_bytes(b"console.log(1)")

    _browser, context, page = _mock_page(_png_bytes())
    unrecorded: set[str] = set()
    spec = br.CaptureSpec(
        static_dir=static,
        origin="http://hg.localhost",
        fixture={
            "api": {"GET /api/ok": {"status": 200, "type": "application/json", "body": '{"a":1}'}},
            "ws": {"demo": ['{"type":"init"}']},
        },
        ws_scene="demo",
    )
    await br.configure_routes(context, page, spec, unrecorded)

    pattern, serve = context.route.await_args.args
    assert pattern == "http://hg.localhost/**"

    async def dispatch(method: str, url: str) -> MagicMock:
        route = MagicMock(fulfill=AsyncMock(), continue_=AsyncMock())
        req = MagicMock(method=method, url=url)
        await serve(route, req)
        return route

    r_hit = await dispatch("GET", "http://hg.localhost/api/ok")
    r_hit.fulfill.assert_awaited_once_with(status=200, content_type="application/json", body='{"a":1}')

    r_miss = await dispatch("GET", "http://hg.localhost/api/missing")
    r_miss.fulfill.assert_awaited_once_with(status=404)
    assert "GET /api/missing" in unrecorded

    r_post = await dispatch("POST", "http://hg.localhost/api/events")
    r_post.fulfill.assert_awaited_once_with(status=204)
    assert "POST /api/events" not in unrecorded

    r_asset = await dispatch("GET", "http://hg.localhost/app.js")
    assert r_asset.fulfill.await_args.kwargs["body"] == b"console.log(1)"

    r_spa = await dispatch("GET", "http://hg.localhost/sessions/123")
    assert r_spa.fulfill.await_args.kwargs["body"] == b"<html>spa</html>"

    r_trav = await dispatch("GET", "http://hg.localhost/%2e%2e/secret.txt")
    r_trav.fulfill.assert_awaited_once_with(status=404)

    r_null = await dispatch("GET", "http://hg.localhost/app%00.js")
    r_null.fulfill.assert_awaited_once_with(status=404)

    ws_pattern, ws_replay = page.route_web_socket.await_args.args
    assert ws_pattern == "ws://hg.localhost/ws"
    ws = MagicMock()
    ws_replay(ws)
    ws.send.assert_called_once_with('{"type":"init"}')


async def test_configure_routes_missing_index_returns_404_and_url_origin(tmp_path):
    empty_static = tmp_path / "empty"
    empty_static.mkdir()
    _browser, context, page = _mock_page(_png_bytes())
    await br.configure_routes(
        context,
        page,
        br.CaptureSpec(static_dir=empty_static, origin="http://hg.localhost"),
        set(),
    )
    serve = context.route.await_args.args[1]
    route = MagicMock(fulfill=AsyncMock(), continue_=AsyncMock())
    await serve(route, MagicMock(method="GET", url="http://hg.localhost/missing"))
    route.fulfill.assert_awaited_once_with(status=404)

    _browser2, context2, page2 = _mock_page(_png_bytes())
    await br.configure_routes(
        context2,
        page2,
        br.CaptureSpec(
            url="http://localhost:5173/app",
            fixture={"api": {"GET /api/ping": {"status": 200, "body": "pong"}}, "ws": {"*": ["hi"]}},
        ),
        set(),
    )
    assert context2.route.await_args.args[0] == "http://localhost:5173/**"
    assert page2.route_web_socket.await_args.args[0] == "ws://localhost:5173/ws"
    serve2 = context2.route.await_args.args[1]
    r_static = MagicMock(fulfill=AsyncMock(), continue_=AsyncMock())
    await serve2(r_static, MagicMock(method="GET", url="http://localhost:5173/main.tsx"))
    r_static.continue_.assert_awaited_once()

    _browser3, context3, page3 = _mock_page(_png_bytes())
    await br.configure_routes(
        context3,
        page3,
        br.CaptureSpec(
            url="http://localhost:5173/",
            fixture={"api": {}, "ws": {"modal": ["frame"]}},
            ws_scene="modal",
        ),
        set(),
    )
    context3.route.assert_not_awaited()
    assert page3.route_web_socket.await_args.args[0] == "ws://localhost:5173/ws"


def test_build_spec_rejects_both_url_and_static_dir(tmp_path):
    args = _build_parser().parse_args([
        "--url", "http://localhost:5173/",
        "--static-dir", str(tmp_path),
    ])
    with pytest.raises(br.BrowserConfigError, match="exactly one"):
        br.build_spec_from_args(args, io.StringIO(""))


def test_repo_ui_scenes_are_valid():
    scenes_path = Path(__file__).resolve().parents[3] / "assets" / "scenes.json"
    scenes = json.loads(scenes_path.read_text(encoding="utf-8"))
    assert set(scenes) >= {"session", "dispatch", "harness", "activity", "finder"}
    for name, cfg in scenes.items():
        steps = br.validate_steps(cfg["steps"])
        assert steps, f"scene {name} has no steps"


def test_main_returns_nonzero_on_page_error_unless_allowed(tmp_path):
    res = br.CaptureResult(shots=[str(tmp_path / "a.png")], page_errors=["ReferenceError: x"])
    with patch("hypergolic.sandbox.browser.cli.capture", AsyncMock(return_value=res)):
        out, err = io.StringIO(), io.StringIO()
        code = br.main(["--url", "http://localhost:5173", "--json", "--no-attach"], io.StringIO(""), out, err)
        assert code == 1
        data = json.loads(out.getvalue())
        assert data["ok"] is False
        assert data["page_errors"] == ["ReferenceError: x"]

        out2, err2 = io.StringIO(), io.StringIO()
        code2 = br.main(
            ["--url", "http://localhost:5173", "--allow-page-errors", "--no-attach"],
            io.StringIO(""),
            out2,
            err2,
        )
        assert code2 == 0
