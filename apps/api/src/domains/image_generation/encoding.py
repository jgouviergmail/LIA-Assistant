"""How the image domain writes an image: flattening, encoding, delivery (ADR-305).

Every vendor client hands back ONE encoded image and its media type — PNG from
OpenAI and Qwen, JPEG from Gemini, which answers nothing else. What reaches the
person is written in the format they chose in their settings
(``users.image_generation_output_format``: png, jpeg or webp), converted here,
once, for every vendor: asking each vendor for it would be one path per vendor,
and Qwen answers with a PNG URL whatever it is asked.

An image already in the chosen format is kept byte for byte: a vendor JPEG
decoded and re-encoded as JPEG would only lose detail a second time. JPEG has no
alpha channel, so transparency is flattened onto white; WebP keeps it. Lossy
encodings use the operator's quality (``IMAGE_GENERATION_ENCODING_QUALITY``), the
same one an edit's source is re-encoded with. The image is already billed when it
is converted, so a conversion that fails delivers it as the vendor sent it rather
than nothing.

Pillow's decode and encode are CPU-heavy: async paths use the ``*_async`` wrapper.
"""

from __future__ import annotations

import asyncio
import io
from dataclasses import dataclass

from PIL import Image

from src.core.config import settings
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)

_FLATTEN_BACKGROUND = (255, 255, 255)

#: What Pillow raises on bytes it cannot decode: not an image, a truncated file,
#: or a decompression bomb.
UNREADABLE_IMAGE_ERRORS: tuple[type[Exception], ...] = (OSError, Image.DecompressionBombError)
#: What a conversion can raise besides: an encoder this Pillow build lacks
#: (``KeyError``) or a mode it refuses (``ValueError``).
_CONVERSION_ERRORS: tuple[type[Exception], ...] = (*UNREADABLE_IMAGE_ERRORS, KeyError, ValueError)


@dataclass(frozen=True)
class OutputFormat:
    """One format a person may receive their images in.

    Attributes:
        pillow_format: Pillow's name for the encoder.
        mime_type: What the attachment is served as.
        extension: The stored file's extension.
    """

    pillow_format: str
    mime_type: str
    extension: str


#: Keyed by the preference's vocabulary (``IMAGE_GENERATION_VALID_FORMATS``); a
#: test holds the two equal.
OUTPUT_FORMATS: dict[str, OutputFormat] = {
    "png": OutputFormat("PNG", "image/png", "png"),
    "jpeg": OutputFormat("JPEG", "image/jpeg", "jpg"),
    "webp": OutputFormat("WEBP", "image/webp", "webp"),
}

#: The same formats keyed by media type: what a client may hand back.
_FORMATS_BY_MIME_TYPE: dict[str, OutputFormat] = {
    output.mime_type: output for output in OUTPUT_FORMATS.values()
}


@dataclass(frozen=True)
class DeliveredImage:
    """An image as it is stored and served.

    Attributes:
        data: The encoded image.
        mime_type: Its media type.
        extension: Its file extension.
    """

    data: bytes
    mime_type: str
    extension: str


def flatten_to_rgb(img: Image.Image) -> Image.Image:
    """Flatten transparency onto white; convert any other mode to RGB."""
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        background = Image.new("RGB", rgba.size, _FLATTEN_BACKGROUND)
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return img if img.mode == "RGB" else img.convert("RGB")


def encode_image(img: Image.Image, fmt: str, **params: int) -> bytes:
    """Encode ``img`` in Pillow's ``fmt`` with the given encoder parameters."""
    buf = io.BytesIO()
    img.save(buf, format=fmt, **params)
    return buf.getvalue()


def _for_webp(img: Image.Image) -> Image.Image:
    """RGB or RGBA — the modes the WebP encoder takes — keeping any alpha."""
    if img.mode in ("RGB", "RGBA"):
        return img
    has_alpha = img.mode in ("LA", "PA") or "transparency" in img.info
    return img.convert("RGBA" if has_alpha else "RGB")


#: The modes the PNG encoder writes; any other (CMYK, YCbCr) is written as RGB.
_PNG_MODES = frozenset({"1", "L", "LA", "I", "I;16", "P", "RGB", "RGBA"})


def _convert(image: bytes, target: OutputFormat) -> bytes:
    """Decode ``image`` and encode it as ``target`` (CPU-heavy: call off the loop)."""
    with Image.open(io.BytesIO(image)) as img:
        img.load()
        if target.pillow_format == "PNG":
            return encode_image(img if img.mode in _PNG_MODES else img.convert("RGB"), "PNG")
        converted = flatten_to_rgb(img) if target.pillow_format == "JPEG" else _for_webp(img)
        return encode_image(
            converted, target.pillow_format, quality=settings.image_generation_encoding_quality
        )


def encode_for_delivery(image: bytes, mime_type: str, output_format: str) -> DeliveredImage:
    """Write a vendor's image in the format the person chose.

    Args:
        image: The encoded image a client returned.
        mime_type: Its media type, as the client declared it.
        output_format: The person's preference (``png``, ``jpeg`` or ``webp``).

    Returns:
        The image to store: the vendor's bytes when they already are in the
        chosen format, else their conversion. An unknown format or a conversion
        that fails delivers the vendor's bytes, logged.

    Raises:
        ValueError: When ``mime_type`` is no format this domain delivers — a
            client broke its contract.
    """
    source = _FORMATS_BY_MIME_TYPE.get(mime_type)
    if source is None:
        raise ValueError(f"A client returned an image of unsupported type {mime_type!r}")
    as_sent = DeliveredImage(image, source.mime_type, source.extension)
    target = OUTPUT_FORMATS.get(output_format)
    if target is None:
        logger.warning("image_output_format_unknown", output_format=output_format)
        return as_sent
    if target is source:
        return as_sent
    try:
        data = _convert(image, target)
    except _CONVERSION_ERRORS as exc:
        logger.warning(
            "image_output_conversion_failed",
            output_format=output_format,
            error_type=type(exc).__name__,
        )
        return as_sent
    return DeliveredImage(data, target.mime_type, target.extension)


async def encode_for_delivery_async(
    image: bytes, mime_type: str, output_format: str
) -> DeliveredImage:
    """Off-loop :func:`encode_for_delivery`; always use it on async paths."""
    return await asyncio.to_thread(encode_for_delivery, image, mime_type, output_format)
