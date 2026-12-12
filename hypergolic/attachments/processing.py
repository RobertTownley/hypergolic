import base64
import io
from pathlib import Path, PurePosixPath

from PIL import Image

from hypergolic.json_types import JsonObject

ANTHROPIC_MAX_BYTES = 3_800_000  # ~3.8MB to leave headroom under 4MB
MAX_DIMENSION = 2048
SUPPORTED_MEDIA_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}
SUPPORTED_DOCUMENT_TYPES = {"application/pdf"}
IMAGE_EXTENSIONS = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}


def media_type_for_path(path: str | Path) -> str | None:
    suffix = Path(path).suffix.lower() if isinstance(path, Path) else PurePosixPath(path).suffix.lower()
    return IMAGE_EXTENSIONS.get(suffix)


def build_image_block(data: bytes, media_type: str) -> JsonObject:
    if media_type not in SUPPORTED_MEDIA_TYPES:
        raise ValueError(f"Unsupported image media type: {media_type!r}")
    encoded, out_media_type = process_image(data, media_type)
    return {
        "type": "image",
        "source": {"type": "base64", "media_type": out_media_type, "data": encoded},
    }


def build_image_block_from_file(path: str | Path) -> JsonObject:
    file_path = Path(path)
    media_type = media_type_for_path(file_path)
    if media_type is None:
        raise ValueError(f"Unsupported image extension: {file_path.suffix or '<none>'}")
    return build_image_block(file_path.read_bytes(), media_type)


def process_pdf(data: bytes) -> str:
    return base64.standard_b64encode(data).decode("ascii")


def process_image(data: bytes, media_type: str) -> tuple[str, str]:
    if media_type == "image/gif":
        encoded = base64.standard_b64encode(data).decode("ascii")
        if len(data) <= ANTHROPIC_MAX_BYTES:
            return encoded, media_type
        raise ValueError("GIF too large and cannot be resized")

    img = Image.open(io.BytesIO(data))

    if img.mode in ("RGBA", "P") and media_type == "image/jpeg":
        img = img.convert("RGB")
    elif img.mode == "P":
        img = img.convert("RGBA")

    img.thumbnail((MAX_DIMENSION, MAX_DIMENSION), Image.Resampling.LANCZOS)

    output_format = "JPEG" if media_type == "image/jpeg" else "PNG"
    output_media = "image/jpeg" if output_format == "JPEG" else "image/png"

    quality = 95
    while quality >= 20:
        buf = io.BytesIO()
        save_kwargs: dict[str, int | bool] = {}
        if output_format == "JPEG":
            save_kwargs["quality"] = quality
            save_kwargs["optimize"] = True
        img.save(buf, format=output_format, **save_kwargs)
        raw = buf.getvalue()
        if len(raw) <= ANTHROPIC_MAX_BYTES:
            return base64.standard_b64encode(raw).decode("ascii"), output_media
        quality -= 10

    for scale in [0.75, 0.5, 0.25]:
        new_size = (int(img.width * scale), int(img.height * scale))
        scaled = img.resize(new_size, Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        save_kwargs = {}
        if output_format == "JPEG":
            save_kwargs["quality"] = 60
            save_kwargs["optimize"] = True
        scaled.save(buf, format=output_format, **save_kwargs)
        raw = buf.getvalue()
        if len(raw) <= ANTHROPIC_MAX_BYTES:
            return base64.standard_b64encode(raw).decode("ascii"), output_media

    raise ValueError("Unable to compress image below size limit")
