"""Unit tests for the image a person receives, in the format they chose (ADR-305)."""

from __future__ import annotations

import io

import pytest
from PIL import Image
from structlog.testing import capture_logs

from src.core.config import settings
from src.core.constants import IMAGE_GENERATION_VALID_FORMATS
from src.domains.image_generation.encoding import (
    OUTPUT_FORMATS,
    encode_for_delivery,
    encode_for_delivery_async,
)

pytestmark = pytest.mark.unit


def _png(mode: str = "RGBA", size: tuple[int, int] = (64, 48)) -> bytes:
    """A PNG whose left half is fully transparent red and right half opaque blue."""
    img = Image.new(mode, size, (0, 0, 255, 255) if mode == "RGBA" else (0, 0, 255))
    if mode == "RGBA":
        for x in range(size[0] // 2):
            for y in range(size[1]):
                img.putpixel((x, y), (255, 0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _jpeg(size: tuple[int, int] = (64, 48)) -> bytes:
    """An opaque JPEG, as a vendor that only answers JPEG returns it."""
    buf = io.BytesIO()
    Image.new("RGB", size, (200, 120, 40)).save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def _open(data: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(data))
    img.load()
    return img


def _pixel(img: Image.Image, xy: tuple[int, int]) -> tuple[int, ...]:
    value = img.getpixel(xy)
    assert isinstance(value, tuple)
    return value


class TestTheVocabulary:
    def test_every_format_a_person_may_choose_is_delivered(self) -> None:
        """The preference's validator and the encoder table name ONE vocabulary."""
        assert set(OUTPUT_FORMATS) == set(IMAGE_GENERATION_VALID_FORMATS)


class TestEncodeForDelivery:
    def test_a_png_is_kept_byte_for_byte(self) -> None:
        png = _png()
        delivered = encode_for_delivery(png, "image/png", "png")
        assert delivered.data is png
        assert (delivered.mime_type, delivered.extension) == ("image/png", "png")

    def test_a_vendor_jpeg_is_kept_byte_for_byte_when_jpeg_is_chosen(self) -> None:
        """Never decoded and re-encoded: a second lossy pass only loses detail."""
        jpeg = _jpeg()
        delivered = encode_for_delivery(jpeg, "image/jpeg", "jpeg")
        assert delivered.data is jpeg
        assert (delivered.mime_type, delivered.extension) == ("image/jpeg", "jpg")

    def test_a_vendor_jpeg_becomes_a_png_when_png_is_chosen(self) -> None:
        delivered = encode_for_delivery(_jpeg(), "image/jpeg", "png")

        img = _open(delivered.data)
        assert img.format == "PNG" and img.size == (64, 48)
        assert (delivered.mime_type, delivered.extension) == ("image/png", "png")

    def test_a_vendor_jpeg_becomes_a_webp_when_webp_is_chosen(self) -> None:
        delivered = encode_for_delivery(_jpeg(), "image/jpeg", "webp")

        assert _open(delivered.data).format == "WEBP"
        assert (delivered.mime_type, delivered.extension) == ("image/webp", "webp")

    def test_a_cmyk_jpeg_still_becomes_a_png(self) -> None:
        """PNG has no CMYK mode: written as RGB rather than failing over to the JPEG."""
        buf = io.BytesIO()
        Image.new("CMYK", (32, 32), (0, 128, 255, 0)).save(buf, format="JPEG")
        delivered = encode_for_delivery(buf.getvalue(), "image/jpeg", "png")

        img = _open(delivered.data)
        assert (img.format, img.mode) == ("PNG", "RGB")
        assert delivered.mime_type == "image/png"

    def test_a_source_type_no_format_delivers_is_refused(self) -> None:
        """A client returns png or jpeg; anything else breaks the client contract."""
        with pytest.raises(ValueError, match="image/gif"):
            encode_for_delivery(b"GIF89a", "image/gif", "png")

    def test_jpeg_flattens_transparency_onto_white(self) -> None:
        delivered = encode_for_delivery(_png(), "image/png", "jpeg")

        img = _open(delivered.data)
        assert (img.format, img.mode) == ("JPEG", "RGB")
        assert (delivered.mime_type, delivered.extension) == ("image/jpeg", "jpg")
        # The transparent half became white, not black nor red.
        assert all(channel > 240 for channel in _pixel(img, (5, 5)))

    def test_webp_keeps_transparency(self) -> None:
        delivered = encode_for_delivery(_png(), "image/png", "webp")

        img = _open(delivered.data)
        assert (img.format, img.mode) == ("WEBP", "RGBA")
        assert (delivered.mime_type, delivered.extension) == ("image/webp", "webp")
        assert _pixel(img, (5, 5))[3] == 0

    def test_an_opaque_png_becomes_an_opaque_webp(self) -> None:
        img = _open(encode_for_delivery(_png(mode="RGB"), "image/png", "webp").data)
        assert img.mode == "RGB"

    def test_the_operator_s_quality_is_the_encoder_s(self, monkeypatch: pytest.MonkeyPatch) -> None:
        photo = Image.effect_noise((256, 256), 64).convert("RGB")
        buf = io.BytesIO()
        photo.save(buf, format="PNG")
        png = buf.getvalue()

        monkeypatch.setattr(settings, "image_generation_encoding_quality", 95)
        fine = encode_for_delivery(png, "image/png", "jpeg")
        monkeypatch.setattr(settings, "image_generation_encoding_quality", 20)
        coarse = encode_for_delivery(png, "image/png", "jpeg")

        assert len(coarse.data) < len(fine.data)

    def test_an_image_that_cannot_be_converted_is_delivered_as_the_vendor_sent_it(self) -> None:
        """It was billed: the person gets it in its own format rather than not at all."""
        broken = b"\x89PNG\r\n\x1a\n" + b"not really"
        with capture_logs() as logs:
            delivered = encode_for_delivery(broken, "image/png", "webp")

        assert delivered.data is broken and delivered.mime_type == "image/png"
        assert [e["event"] for e in logs] == ["image_output_conversion_failed"]

    def test_a_jpeg_that_cannot_be_converted_keeps_its_jpeg_type(self) -> None:
        broken = b"\xff\xd8\xff" + b"truncated"
        with capture_logs() as logs:
            delivered = encode_for_delivery(broken, "image/jpeg", "png")

        assert delivered.data is broken
        assert (delivered.mime_type, delivered.extension) == ("image/jpeg", "jpg")
        assert [e["event"] for e in logs] == ["image_output_conversion_failed"]

    def test_an_unknown_format_is_delivered_as_the_vendor_sent_it_and_said(self) -> None:
        jpeg = _jpeg()
        with capture_logs() as logs:
            delivered = encode_for_delivery(jpeg, "image/jpeg", "tiff")

        assert delivered.data is jpeg and delivered.extension == "jpg"
        assert [e["event"] for e in logs] == ["image_output_format_unknown"]

    async def test_the_async_wrapper_converts_off_the_loop(self) -> None:
        delivered = await encode_for_delivery_async(_png(), "image/png", "jpeg")
        assert _open(delivered.data).format == "JPEG"
