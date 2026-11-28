"""Embedded pictures are inert, bounded presentation data, never remote requests."""

from io import BytesIO
from uuid import uuid4

import pytest
from docx import Document
from docx.shared import Inches
from PIL import Image

from src.core.config import settings
from src.domains.writing.word_files import import_word, render_word
from src.domains.writing.word_images import raster_picture
from src.domains.writing.word_layout import read_word_presentation

pytestmark = pytest.mark.unit


def test_embedded_picture_keeps_its_position_dimensions_and_original_download() -> None:
    picture = BytesIO()
    Image.new("RGB", (40, 20), "blue").save(picture, format="PNG")
    picture.seek(0)
    document = Document()
    paragraph = document.add_paragraph("Before 🌱")
    paragraph.add_run().add_picture(picture, width=Inches(1))
    paragraph.add_run("After")
    stream = BytesIO()
    document.save(stream)
    raw = stream.getvalue()
    imported = import_word(uuid4(), "picture.docx", raw)
    native = read_word_presentation(raw).paragraphs[0].model_dump()
    image = native["pictures"][0]
    assert image["offset"] == 9  # Browser UTF-16 positions include the emoji's surrogate pair.
    assert image["width_pt"] == 72
    assert image["height_pt"] == 36
    assert image["data_url"].startswith("data:image/png;base64,")
    assert render_word(raw, imported.word_blocks) == raw


def test_raster_limits_are_independent_and_zero_disables_each_usage_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    image = BytesIO()
    Image.new("RGB", (20, 10), "blue").save(image, format="PNG")
    raw = image.getvalue()
    monkeypatch.setattr(settings, "writing_max_image_bytes", len(raw) - 1)
    assert raster_picture(raw) is None
    monkeypatch.setattr(settings, "writing_max_image_bytes", 0)
    monkeypatch.setattr(settings, "writing_image_max_pixels", 199)
    assert raster_picture(raw) is None
    monkeypatch.setattr(settings, "writing_image_max_pixels", 0)
    assert raster_picture(raw) == (raw, "image/png")
