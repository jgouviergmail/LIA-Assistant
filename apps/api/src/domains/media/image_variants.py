"""A Media picture drawn for the frame that shows it (lot N, 2026-11-27).

The guide's pictures come in two shapes (measured on one evening of the French guide: 57 %
landscape stills, 43 % portrait key art, 3:4) and at their host's size (1920 x 1080, a
480 px logo). A frame is NAMED by the page (``MEDIA_IMAGE_VARIANTS``), and the picture is
composed for it here:

- every still frame is landscape (16:9), so a landscape still fills it, cropped evenly
  where it is wider or taller than the frame;
- a portrait is shown WHOLE, over a blurred and dimmed fill of itself, so that a card of
  the guide never shows a band cut out of a poster;
- a logo is fitted inside its frame, its transparency kept.

What leaves is WebP. The work is synchronous and CPU-bound: its caller runs it off the
event loop (``asyncio.to_thread``). A source that is no readable picture, or decodes past
``MEDIA_IMAGE_MAX_PIXELS``, raises ``UnreadablePicture``.
"""

from __future__ import annotations

import io
import warnings
from typing import TYPE_CHECKING, Final

from src.core.constants import (
    MEDIA_IMAGE_MAX_PIXELS,
    MEDIA_IMAGE_VARIANT_LOGO,
    MEDIA_IMAGE_VARIANT_QUALITY,
    MEDIA_IMAGE_VARIANTS,
)

if TYPE_CHECKING:
    from PIL.Image import Image as PillowImage

VARIANT_CONTENT_TYPE: Final = "image/webp"
#: How far a portrait's fill is blurred, as a share of the frame's width, and dimmed.
_FILL_BLUR_SHARE: Final = 0.045
_FILL_DIM: Final = 0.72


class UnreadablePicture(Exception):
    """The source is no picture this module can draw (unreadable, or too many pixels)."""


def _opened(data: bytes, frame: tuple[int, int]) -> PillowImage:
    """The source decoded, a JPEG at a reduced scale close to its frame."""
    from PIL import Image, UnidentifiedImageError

    try:
        with warnings.catch_warnings():
            # A bomb is refused, never decoded: the warning is an error here.
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            picture = Image.open(io.BytesIO(data))
            if picture.width * picture.height > MEDIA_IMAGE_MAX_PIXELS:
                raise UnreadablePicture("too many pixels")
            picture.draft("RGB", (frame[0] * 2, frame[1] * 2))
            picture.load()
    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        OSError,
        ValueError,
        SyntaxError,
    ) as exc:
        raise UnreadablePicture(type(exc).__name__) from exc
    return picture


def _logo(picture: PillowImage, frame: tuple[int, int]) -> PillowImage:
    """A logo inside its frame, transparency kept, never enlarged."""
    from PIL import Image

    logo = picture.convert("RGBA")
    logo.thumbnail(frame, Image.Resampling.LANCZOS)
    return logo


def _still(picture: PillowImage, frame: tuple[int, int]) -> PillowImage:
    """A still or key art in its frame: filled, or whole over its own blurred fill."""
    from PIL import Image, ImageFilter, ImageOps

    source = picture.convert("RGB")
    if source.width >= source.height:
        return ImageOps.fit(source, frame, Image.Resampling.LANCZOS)
    fill = ImageOps.fit(source, frame, Image.Resampling.BILINEAR)
    fill = fill.filter(ImageFilter.GaussianBlur(frame[0] * _FILL_BLUR_SHARE))
    fill = Image.eval(fill, lambda value: int(value * _FILL_DIM))
    whole = source.copy()
    whole.thumbnail(frame, Image.Resampling.LANCZOS)
    fill.paste(whole, ((frame[0] - whole.width) // 2, (frame[1] - whole.height) // 2))
    return fill


def compose_variant(data: bytes, variant: str) -> bytes:
    """The picture composed for a named frame, as WebP.

    Args:
        data: The source image's bytes (JPEG, PNG or WebP).
        variant: A key of ``MEDIA_IMAGE_VARIANTS``.

    Returns:
        The WebP bytes of the picture at its frame's size (a logo: within it).

    Raises:
        KeyError: The variant is not declared.
        UnreadablePicture: The source cannot be drawn.
    """
    frame = MEDIA_IMAGE_VARIANTS[variant]
    picture = _opened(data, frame)
    drawn = _logo(picture, frame) if variant == MEDIA_IMAGE_VARIANT_LOGO else _still(picture, frame)
    out = io.BytesIO()
    drawn.save(out, "WEBP", quality=MEDIA_IMAGE_VARIANT_QUALITY, method=4)
    return out.getvalue()
