"""Bounded raster decoding for public illustrations; callers own the off-loop execution."""

import io
import threading
import warnings

from src.core.constants import PUBLIC_PICTURE_DECODE_SLOTS

_PICTURE_SLOTS = threading.BoundedSemaphore(PUBLIC_PICTURE_DECODE_SLOTS)

#: The rasters an illustration may arrive in.
PICTURE_FORMATS: frozenset[str] = frozenset({"JPEG", "PNG", "WEBP"})
#: A product icon may also be a favicon (ICO) or a still GIF; SVG stays refused (markup).
ICON_FORMATS: frozenset[str] = PICTURE_FORMATS | {"ICO", "GIF"}


class PictureRefusal(ValueError):
    """The supplied bytes cannot become an admitted static raster."""


class PictureBusy(PictureRefusal):
    """No decoding capacity became available; this says nothing about the supplied bytes."""


def safe_picture(
    data: bytes,
    *,
    max_pixels: int,
    edge: int,
    quality: int,
    wait_seconds: float = 0,
    formats: frozenset[str] = PICTURE_FORMATS,
    backdrop: str | None = "white",
) -> bytes:
    """Keep the whole first frame, correct orientation and discard all publisher metadata.

    Args:
        data: Bytes already bounded by the network reader.
        max_pixels: Maximum decoded source area, checked before loading pixels.
        edge: Maximum delivered dimension; small images are never enlarged.
        quality: Caller-owned WebP encoding quality.
        wait_seconds: Bounded off-loop wait for a decoder slot; zero refuses immediately.
        formats: The source formats admitted (an icon adds ICO and GIF).
        backdrop: The colour transparency is flattened on; None keeps it (an icon drawn
            on the page's theme).

    Returns:
        A fresh static WebP with no inherited metadata.

    Raises:
        PictureRefusal: Unsupported, corrupt or oversized pixels.
        PictureBusy: The bounded decoder wait elapsed without capacity.
    """
    # The thread retains its slot even when its async caller is cancelled.
    if not _PICTURE_SLOTS.acquire(timeout=wait_seconds):
        raise PictureBusy("busy")
    try:
        return _decode_picture(
            data,
            max_pixels=max_pixels,
            edge=edge,
            quality=quality,
            formats=formats,
            backdrop=backdrop,
        )
    finally:
        _PICTURE_SLOTS.release()


def _decode_picture(
    data: bytes,
    *,
    max_pixels: int,
    edge: int,
    quality: int,
    formats: frozenset[str],
    backdrop: str | None,
) -> bytes:
    """Decode only while holding one bounded process slot, dropping every inherited metadata."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as original:
                if original.format not in formats:
                    raise PictureRefusal("format")
                if original.width * original.height > max_pixels:
                    raise PictureRefusal("pixels")
                original.load()
                with ImageOps.exif_transpose(original) as upright:
                    upright.thumbnail((edge, edge), Image.Resampling.LANCZOS)
                    with upright.convert("RGBA") as pixels:
                        # A new image prevents EXIF/ICC/comments from following a conversion.
                        mode, fill = (
                            ("RGBA", (0, 0, 0, 0)) if backdrop is None else ("RGB", backdrop)
                        )
                        with Image.new(mode, pixels.size, fill) as clean:
                            clean.paste(pixels, mask=pixels.getchannel("A"))
                            output = io.BytesIO()
                            clean.save(output, format="WEBP", quality=quality)
                            return output.getvalue()
    except (
        UnidentifiedImageError,
        OSError,
        SyntaxError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        ValueError,
    ) as exc:
        raise PictureRefusal(type(exc).__name__) from exc
