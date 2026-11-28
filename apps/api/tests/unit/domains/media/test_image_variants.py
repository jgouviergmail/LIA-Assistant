"""A Media picture drawn for its frame (lot N): filled, whole over its own fill, or a fitted logo."""

from __future__ import annotations

import io
from typing import get_args

import pytest
from PIL import Image

from src.core.constants import (
    MEDIA_IMAGE_MAX_PIXELS,
    MEDIA_IMAGE_VARIANT_HERO,
    MEDIA_IMAGE_VARIANT_LOGO,
    MEDIA_IMAGE_VARIANT_ROW,
    MEDIA_IMAGE_VARIANTS,
)
from src.domains.media import image_variants
from src.domains.media.image_variants import (
    VARIANT_CONTENT_TYPE,
    UnreadablePicture,
    compose_variant,
)
from src.domains.media.schemas import ImageVariant

pytestmark = pytest.mark.unit

RED = (220, 20, 20)
BLUE = (20, 20, 220)


def _jpeg(size: tuple[int, int], colour: tuple[int, int, int] = RED) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, "JPEG", quality=90)
    return out.getvalue()


def _split_portrait(size: tuple[int, int]) -> bytes:
    """A portrait whose top half is red and bottom half blue: a crop would lose one of them."""
    picture = Image.new("RGB", size, RED)
    picture.paste(BLUE, (0, size[1] // 2, size[0], size[1]))
    out = io.BytesIO()
    picture.save(out, "PNG")
    return out.getvalue()


def _drawn(data: bytes) -> Image.Image:
    picture = Image.open(io.BytesIO(data))
    picture.load()
    return picture


def _near(pixel: tuple[int, ...], colour: tuple[int, int, int], tolerance: int = 40) -> bool:
    return all(abs(got - want) <= tolerance for got, want in zip(pixel[:3], colour, strict=True))


def test_the_api_names_exactly_the_declared_frames() -> None:
    """The route's vocabulary is the table's keys: a frame added to one exists in the other."""
    assert set(get_args(ImageVariant.__value__)) == set(MEDIA_IMAGE_VARIANTS)


def test_every_still_frame_is_landscape() -> None:
    """A portrait frame cut the stills of a real evening to 38 % of their width (2026-11-28).

    The composer shows a portrait whole over its fill BECAUSE every still frame is wider
    than tall: a frame that is not would crop every still of the guide.
    """
    stills = {name: size for name, size in MEDIA_IMAGE_VARIANTS.items() if name != "logo"}
    assert stills
    for name, (width, height) in stills.items():
        assert width * 9 == height * 16, name


@pytest.mark.parametrize("variant", [MEDIA_IMAGE_VARIANT_ROW, MEDIA_IMAGE_VARIANT_HERO])
def test_a_landscape_still_fills_its_frame(variant: str) -> None:
    drawn = _drawn(compose_variant(_jpeg((1920, 1080)), variant))
    assert drawn.format == "WEBP"
    assert drawn.size == MEDIA_IMAGE_VARIANTS[variant]
    # Filled edge to edge: the corners are the picture's own colour, never a fill's.
    assert _near(drawn.convert("RGB").getpixel((0, 0)), RED)
    assert _near(drawn.convert("RGB").getpixel((drawn.width - 1, drawn.height - 1)), RED)


def test_a_wider_still_is_cropped_evenly_to_the_frame() -> None:
    drawn = _drawn(compose_variant(_jpeg((2400, 800)), MEDIA_IMAGE_VARIANT_ROW))
    assert drawn.size == MEDIA_IMAGE_VARIANTS[MEDIA_IMAGE_VARIANT_ROW]


def test_a_portrait_is_shown_whole_over_its_own_dimmed_fill() -> None:
    """Never a band cut out of a poster: its top AND its bottom are in the frame."""
    width, height = MEDIA_IMAGE_VARIANTS[MEDIA_IMAGE_VARIANT_ROW]
    drawn = _drawn(compose_variant(_split_portrait((600, 800)), MEDIA_IMAGE_VARIANT_ROW)).convert(
        "RGB"
    )
    assert drawn.size == (width, height)
    centre = width // 2
    assert _near(drawn.getpixel((centre, height // 6)), RED)
    assert _near(drawn.getpixel((centre, height - height // 6)), BLUE)
    # Beside the poster, the fill: the picture's colours, dimmed, never the poster's own.
    side = drawn.getpixel((4, height // 6))
    assert side[0] > side[2], "the fill keeps the picture's hue"
    assert side[0] < RED[0] - 30, "the fill is dimmed, so the poster reads apart from it"


def test_a_logo_is_fitted_inside_its_frame_with_its_transparency() -> None:
    logo = Image.new("RGBA", (480, 240), (0, 0, 0, 0))
    logo.paste((10, 120, 200, 255), (120, 60, 360, 180))
    out = io.BytesIO()
    logo.save(out, "PNG")
    drawn = _drawn(compose_variant(out.getvalue(), MEDIA_IMAGE_VARIANT_LOGO))
    frame = MEDIA_IMAGE_VARIANTS[MEDIA_IMAGE_VARIANT_LOGO]
    assert drawn.width <= frame[0] and drawn.height <= frame[1]
    assert drawn.width == frame[0], "a wide logo takes the frame's width, its ratio kept"
    assert drawn.height == frame[1] // 2
    assert drawn.convert("RGBA").getpixel((0, 0))[3] == 0, "the transparent margin stays so"


def test_a_small_logo_is_never_enlarged() -> None:
    out = io.BytesIO()
    Image.new("RGBA", (40, 40), (1, 2, 3, 255)).save(out, "PNG")
    assert _drawn(compose_variant(out.getvalue(), MEDIA_IMAGE_VARIANT_LOGO)).size == (40, 40)


def test_the_frame_picture_is_far_lighter_than_its_source() -> None:
    noisy = Image.effect_noise((1920, 1080), 60).convert("RGB")
    out = io.BytesIO()
    noisy.save(out, "JPEG", quality=85)
    source = out.getvalue()
    assert len(compose_variant(source, MEDIA_IMAGE_VARIANT_ROW)) * 8 < len(source)


@pytest.mark.parametrize("data", [b"", b"not a picture", b"\xff\xd8\xff\x00truncated"])
def test_what_is_no_picture_is_refused(data: bytes) -> None:
    with pytest.raises(UnreadablePicture):
        compose_variant(data, MEDIA_IMAGE_VARIANT_ROW)


def test_a_picture_past_the_pixel_ceiling_is_refused_before_it_is_decoded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(image_variants, "MEDIA_IMAGE_MAX_PIXELS", 100 * 100)
    assert MEDIA_IMAGE_MAX_PIXELS > 1920 * 1080, "a full HD still is always drawn"
    with pytest.raises(UnreadablePicture):
        compose_variant(_jpeg((200, 200)), MEDIA_IMAGE_VARIANT_ROW)


def test_an_undeclared_frame_is_a_programming_error() -> None:
    with pytest.raises(KeyError):
        compose_variant(_jpeg((10, 10)), "poster")


def test_the_frame_picture_says_its_type() -> None:
    assert VARIANT_CONTENT_TYPE == "image/webp"
