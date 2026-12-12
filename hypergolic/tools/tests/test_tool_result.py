"""Tests for hypergolic.harness.primitives.ToolResult helpers."""

import io

import pytest
from PIL import Image

from hypergolic.harness.primitives.results import CommandResult, ToolResult


def _png_bytes(color: tuple[int, int, int] = (255, 0, 0)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), color).save(buf, format="PNG")
    return buf.getvalue()


def test_text_constructor_builds_single_text_block():
    output = ToolResult.text("hello")
    assert output.content == [{"type": "text", "text": "hello"}]
    assert output.is_error is False


def test_text_constructor_with_flags():
    output = ToolResult.text("boom", is_error=True)
    assert output.is_error is True


def test_append_text_returns_new_instance_with_block_appended():
    original = ToolResult.text("first")
    appended = original.append_text("second")

    assert appended is not original
    assert appended.content == [
        {"type": "text", "text": "first"},
        {"type": "text", "text": "second"},
    ]
    assert original.content == [{"type": "text", "text": "first"}]


def test_append_text_preserves_flags():
    original = ToolResult.text("x", is_error=True)
    appended = original.append_text("y")
    assert appended.is_error is True


def test_iter_text_blocks_yields_only_text_blocks():
    output = ToolResult(content=[
        {"type": "text", "text": "a"},
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "xxx"}},
        {"type": "text", "text": "b"},
    ])
    blocks = list(output.iter_text_blocks())
    assert len(blocks) == 2
    assert [b["text"] for b in blocks] == ["a", "b"]


def test_iter_text_blocks_empty_content():
    output = ToolResult()
    assert list(output.iter_text_blocks()) == []


def test_total_text_chars_sums_across_text_blocks():
    output = ToolResult(content=[
        {"type": "text", "text": "hello"},
        {"type": "text", "text": "world!"},
    ])
    assert output.total_text_chars() == len("hello") + len("world!")


def test_total_text_chars_ignores_non_text_blocks():
    output = ToolResult(content=[
        {"type": "text", "text": "abc"},
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "xxx"}},
    ])
    assert output.total_text_chars() == 3


def test_total_text_chars_empty():
    assert ToolResult().total_text_chars() == 0


def test_first_text():
    assert ToolResult.text("hello").first_text() == "hello"

    with pytest.raises(IndexError, match="no content blocks"):
        ToolResult().first_text()

    image = ToolResult(content=[
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "x"}},
    ])
    with pytest.raises(TypeError, match="Expected text block, got 'image'"):
        image.first_text()


def test_execution_metrics_preserved_across_transforms():
    from hypergolic.invocations.recorder import Invocation
    from hypergolic.sandbox.manager.types import ExecResult
    from hypergolic.sandbox.tool.exec import _format_result
    from hypergolic.tools.output_shaping import shape_tool_output
    from hypergolic.tools.truncation import truncate_tool_output

    res = _format_result(ExecResult(stdout="hello", stderr="warn", returncode=2), "hello", [])
    assert (res.exit_code, res.stdout_size, res.stderr_size) == (2, 5, 4)

    for transformed in (
        res.append_text("extra"),
        shape_tool_output(res),
        truncate_tool_output(res, limit=3),
    ):
        assert (transformed.exit_code, transformed.stdout_size, transformed.stderr_size) == (2, 5, 4)

    inv = Invocation(
        session_id="s1", tool_name="cmd", params={"command": "false"},
        tool_use_id="tu1", exit_code=2, stdout_size=5, stderr_size=4,
    )
    row = inv.row()
    assert (row.exit_code, row.stdout_size, row.stderr_size) == (2, 5, 4)
    assert row.stdout is None and row.stderr is None


def test_tool_result_image_helpers(tmp_path):
    png = _png_bytes()
    path = tmp_path / "shot.png"
    path.write_bytes(png)

    res = ToolResult.image(png, "image/png", text="captured")
    assert res.first_text() == "captured"
    images = list(res.iter_image_blocks())
    assert len(images) == 1
    assert images[0]["type"] == "image"

    from_file = ToolResult.image_file(path).append_image(png, "image/png")
    assert len(list(from_file.iter_image_blocks())) == 2

    appended = ToolResult.text("note").append_image_file(path)
    assert appended.first_text() == "note"
    assert len(list(appended.iter_image_blocks())) == 1

    bad = tmp_path / "doc.pdf"
    bad.write_bytes(b"pdf")
    with pytest.raises(ValueError, match="Unsupported image extension"):
        ToolResult.image_file(bad)

    with pytest.raises(ValueError, match="Unsupported image media type"):
        ToolResult.image(png, "application/pdf")


def test_command_result_image_helpers_and_tool_result_adaptation(tmp_path):
    png = _png_bytes()
    path = tmp_path / "shot.png"
    path.write_bytes(png)

    cmd = CommandResult.image(png, "image/png", stdout="ok\n").append_image_file(path)
    assert cmd.stdout == "ok\n"
    assert len(cmd.images) == 2

    from_file = CommandResult.image_file(path, stdout="shot\n").append_image(png, "image/png")
    assert len(from_file.images) == 2

    adapted = CommandResult.from_tool_result(ToolResult.image(png, "image/png", text="hello"))
    assert adapted.stdout == "hello"
    assert adapted.exit_code == 0
    assert len(adapted.images) == 1

    adapted_err = CommandResult.from_tool_result(
        ToolResult.image(png, "image/png", text="failed", is_error=True)
    )
    assert adapted_err.stderr == "failed"
    assert adapted_err.exit_code == 1
    assert len(adapted_err.images) == 1
