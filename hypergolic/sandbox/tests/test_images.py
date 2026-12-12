import base64
import io

from PIL import Image

from hypergolic.sandbox.tool.images import MAX_IMAGES, extract_image_blocks


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), (255, 0, 0)).save(buf, format="PNG")
    return buf.getvalue()


async def test_no_sentinel_passthrough():
    out, blocks = await extract_image_blocks("plain output\n", _fail_fetch)
    assert out == "plain output\n"
    assert blocks == []


async def _fail_fetch(path: str) -> bytes:
    raise AssertionError("must not fetch")


async def test_sentinel_becomes_image_block():
    png = _png_bytes()

    async def fetch(path: str) -> bytes:
        assert path == "/tmp/shot.png"
        return png

    out, blocks = await extract_image_blocks(
        "before\nHYPERGOLIC_IMAGE:/tmp/shot.png\nafter", fetch
    )
    assert out == "before\n[image attached: /tmp/shot.png]\nafter"
    (block,) = blocks
    assert block["type"] == "image"
    source = block["source"]
    assert isinstance(source, dict)
    data = source["data"]
    assert source["media_type"] == "image/png" and isinstance(data, str)
    Image.open(io.BytesIO(base64.b64decode(data)))


async def test_fetch_failure_becomes_note():
    async def fetch(path: str) -> bytes:
        raise RuntimeError("no such file")

    out, blocks = await extract_image_blocks("HYPERGOLIC_IMAGE:/tmp/x.png", fetch)
    assert blocks == []
    assert "no such file" in out


async def test_unsupported_extension():
    out, blocks = await extract_image_blocks("HYPERGOLIC_IMAGE:/tmp/x.pdf", _fail_fetch)
    assert blocks == []
    assert "unsupported extension" in out


async def test_indented_sentinel_is_ignored():
    stdout = "    HYPERGOLIC_IMAGE:/absolute/path.png\n\tHYPERGOLIC_IMAGE:/tmp/a.png\n"
    out, blocks = await extract_image_blocks(stdout, _fail_fetch)
    assert out == stdout
    assert blocks == []


async def test_image_cap():
    png = _png_bytes()

    async def fetch(path: str) -> bytes:
        return png

    stdout = "\n".join(f"HYPERGOLIC_IMAGE:/tmp/{i}.png" for i in range(MAX_IMAGES + 2))
    out, blocks = await extract_image_blocks(stdout, fetch)
    assert len(blocks) == MAX_IMAGES
    assert out.count("skipped") == 2


async def test_custom_max_images_cap():
    png = _png_bytes()

    async def fetch(path: str) -> bytes:
        return png

    stdout = "HYPERGOLIC_IMAGE:/tmp/1.png\nHYPERGOLIC_IMAGE:/tmp/2.png"
    out, blocks = await extract_image_blocks(stdout, fetch, max_images=1)
    assert len(blocks) == 1
    assert out.count("skipped") == 1


async def test_run_in_sandbox_merges_broker_and_sentinel_images_under_cap():
    from unittest.mock import AsyncMock, patch

    from hypergolic.attachments.processing import build_image_block
    from hypergolic.harness.primitives.tool import ToolContext
    from hypergolic.sandbox.manager.types import ExecResult
    from hypergolic.sandbox.tool.exec import run_in_sandbox
    from tests._factories import build_session

    png = _png_bytes()
    broker_imgs = [build_image_block(png, "image/png") for _ in range(3)]
    primary = ExecResult(
        stdout="ok\nHYPERGOLIC_IMAGE:/tmp/a.png\nHYPERGOLIC_IMAGE:/tmp/b.png\n",
        stderr="",
        returncode=0,
        images=broker_imgs,
        dropped_images=1,
    )
    b64_result = ExecResult(
        stdout=base64.b64encode(png).decode("ascii"),
        stderr="",
        returncode=0,
    )
    exec_mock = AsyncMock(side_effect=[primary, b64_result])
    ctx = ToolContext(session=build_session(), broadcast=AsyncMock(), tool_id="cmd")

    with (
        patch("hypergolic.sandbox.tool.exec.sandbox_rows.get", AsyncMock(return_value=object())),
        patch("hypergolic.sandbox.tool.exec.needs_start", return_value=False),
        patch("hypergolic.sandbox.tool.exec.exec_in_sandbox", exec_mock),
        patch("hypergolic.sandbox.manager.repo_report.pop_report_warnings", return_value=[]),
    ):
        res = await run_in_sandbox(ctx, "/tmp/compose.yaml", "render")

    assert not res.is_error
    assert len(list(res.iter_image_blocks())) == MAX_IMAGES
    text = res.first_text()
    assert "[image attached: /tmp/a.png]" in text
    assert "[image /tmp/b.png: skipped" in text
    assert "[images: 1 skipped, max 4 images per command]" in text


async def test_run_exec_populates_broker_images_and_caps_memory():
    from unittest.mock import AsyncMock, patch

    from hypergolic.attachments.processing import build_image_block
    from hypergolic.db.models import DBSandbox
    from hypergolic.sandbox import exec_env
    from hypergolic.sandbox.manager import exec as manager_exec
    from hypergolic.sandbox.manager.types import ExecResult

    img = build_image_block(_png_bytes(), "image/png")
    exec_id = exec_env.register_exec("s-img", "render")

    async def fake_docker(*_args, **_kwargs):
        exec_env.attach_exec_images(exec_id, [img] * (exec_env.MAX_EXEC_IMAGES + 2))
        return ExecResult(stdout="done\n", stderr="", returncode=0)

    sandbox = DBSandbox(
        id="sb1", session_id="s-img", tool_id="cmd",
        config_path="/tmp/c.yaml", compose_project="proj", status="running",
    )
    with patch.object(manager_exec.docker, "_run_docker", AsyncMock(side_effect=fake_docker)):
        res = await manager_exec._run_exec(
            sandbox, "/tmp/proj", "s-img", exec_id, "ctr", "render",
            timeout=10, workdir=None, persist_state=False, restore_cwd=True,
            on_chunk=AsyncMock(),
        )

    assert len(res.images) == exec_env.MAX_EXEC_IMAGES
    assert res.dropped_images == 2
    assert exec_env.lookup_exec(exec_id) is None
    assert exec_env.pop_exec_images(exec_id) == []
    assert exec_env.pop_exec_images_dropped(exec_id) == 0
