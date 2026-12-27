"""What OCR reads: a document's pictures, as bounded pages (owner request 2026-11-26).

The pages are built here, for real (PyMuPDF, Pillow, a zip): what is judged a scan, how a picture
is bounded, in what order a document's pictures come, and what a reader that refuses past its
bound is spared, are behaviours of the bytes, never of a mock.
"""

from __future__ import annotations

import io
import zipfile

import pytest
from PIL import Image

from src.core.constants import DOCUMENT_OCR_MIN_IMAGE_EDGE
from src.domains.document_ocr.pages import (
    downscale,
    embedded_images,
    image_pages,
    pdf_pages,
    render_pdf_pages,
)

pytestmark = pytest.mark.unit


def _png(width: int, height: int, color: str = "white") -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buffer, format="PNG")
    return buffer.getvalue()


def _pdf(*pages: tuple[str, bool]) -> bytes:
    """A PDF whose pages carry the given text and, when asked, a picture."""
    import pymupdf

    doc = pymupdf.open()
    for text, picture in pages:
        page = doc.new_page()
        if picture:
            page.insert_image(page.rect, stream=_png(60, 80))
        if text:
            page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return bytes(data)


def _size(png: bytes) -> tuple[int, int]:
    with Image.open(io.BytesIO(png)) as img:
        return img.size


class TestPdfPages:
    def test_a_page_of_text_is_no_scan_and_a_page_of_picture_is(self) -> None:
        pages = pdf_pages(_pdf(("A page whose words are words, long enough.", False), ("", True)))
        assert [page.needs_ocr for page in pages] == [False, True]
        assert "words are words" in pages[0].text

    def test_a_scan_carrying_only_a_page_number_is_still_a_scan(self) -> None:
        """A stamp or a page number is no text layer: the page's words are its picture."""
        (page,) = pdf_pages(_pdf(("12", True)))
        assert page.needs_ocr

    def test_a_page_of_words_beside_a_picture_keeps_its_words(self) -> None:
        (page,) = pdf_pages(_pdf(("A long paragraph of real text beside a figure.", True)))
        assert not page.needs_ocr

    def test_a_title_page_carrying_a_logo_is_no_scan(self) -> None:
        """A picture in a corner is no page of pictures: it would cost a call for nothing."""
        import pymupdf

        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_image(pymupdf.Rect(36, 36, 136, 136), stream=_png(100, 100))
        page.insert_text((72, 300), "Annual report")
        data = bytes(doc.tobytes())
        doc.close()
        (only,) = pdf_pages(data)
        assert not only.needs_ocr

    def test_a_blank_page_is_no_scan(self) -> None:
        (page,) = pdf_pages(_pdf(("", False)))
        assert not page.needs_ocr

    def test_a_glyph_the_font_names_no_letter_for_costs_no_word(self) -> None:
        """Read as U+0000, it made PostgreSQL refuse the whole document (2026-12-26)."""
        import pymupdf

        doc = pymupdf.open()
        sheet = doc.new_page()
        sheet.insert_text((72, 72), "The boiler")
        (contents,) = sheet.get_contents()
        line = rb"(The boiler\000 is checked each spring)"
        doc.update_stream(contents, b"BT /helv 12 Tf 72 720 Td " + line + b" Tj ET")
        data = bytes(doc.tobytes())
        doc.close()
        with pymupdf.open(stream=data, filetype="pdf") as raw:
            assert "\x00" in raw[0].get_text()

        (page,) = pdf_pages(data)

        assert page.text.split() == ["The", "boiler", "is", "checked", "each", "spring"]


class TestRendering:
    def test_only_the_named_pages_are_rendered_held_to_the_edge(self) -> None:
        data = _pdf(("text", False), ("", True), ("", True))
        rendered = render_pdf_pages(data, [2, 3], max_edge=300)
        assert [page.number for page in rendered] == [2, 3]
        assert all(max(_size(page.png)) <= 300 for page in rendered)

    def test_a_large_picture_is_held_to_the_edge(self) -> None:
        assert max(_size(downscale(_png(4000, 3000), 500))) == 500


class TestImagePages:
    def test_a_picture_is_one_page(self) -> None:
        pictures = image_pages(_png(800, 600), 400, 5, keep_first=False)
        assert pictures.total == 1
        assert [page.number for page in pictures.pages] == [1]
        assert max(_size(pictures.pages[0].png)) == 400

    @staticmethod
    def _tiff(count: int) -> bytes:
        frames = [Image.new("RGB", (300, 400), color) for color in ("red", "green", "blue")][:count]
        buffer = io.BytesIO()
        frames[0].save(buffer, format="TIFF", save_all=True, append_images=frames[1:])
        return buffer.getvalue()

    def test_every_page_of_a_tiff_is_a_page(self) -> None:
        pictures = image_pages(self._tiff(3), 400, 5, keep_first=False)
        assert pictures.total == 3
        assert [page.number for page in pictures.pages] == [1, 2, 3]

    def test_past_the_bound_a_refusing_reader_gets_nothing_rendered(self) -> None:
        pictures = image_pages(self._tiff(3), 400, 2, keep_first=False)
        assert pictures.total is None
        assert pictures.pages == []

    def test_past_the_bound_a_waiting_reader_gets_the_first_pages_and_the_count(self) -> None:
        pictures = image_pages(self._tiff(3), 400, 2, keep_first=True)
        assert pictures.total == 3
        assert [page.number for page in pictures.pages] == [1, 2]

    def test_the_frames_of_an_animation_are_not_pages(self) -> None:
        frames = [Image.new("RGB", (300, 300), color) for color in ("red", "green")]
        buffer = io.BytesIO()
        frames[0].save(buffer, format="GIF", save_all=True, append_images=frames[1:])
        pictures = image_pages(buffer.getvalue(), 400, 5, keep_first=False)
        assert pictures.total == 1


class TestEmbeddedImages:
    @staticmethod
    def _docx(*members: tuple[str, bytes]) -> bytes:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("word/document.xml", "<w:document/>")
            for name, data in members:
                archive.writestr(name, data)
        return buffer.getvalue()

    def test_the_pictures_come_in_the_containers_order_icons_left_out(self) -> None:
        edge = DOCUMENT_OCR_MIN_IMAGE_EDGE
        data = self._docx(
            ("word/media/image1.png", _png(edge * 3, edge * 4, "red")),
            ("word/media/icon.png", _png(edge // 4, edge // 4)),
            ("word/media/image2.jpeg", _png(edge * 3, edge * 4, "blue")),
            ("word/media/vector.emf", b"not a picture a model reads"),
        )
        pictures = embedded_images(data, 500, 10, keep_first=False)
        assert pictures.total == 2
        assert [page.number for page in pictures.pages] == [1, 2]
        with Image.open(io.BytesIO(pictures.pages[0].png)) as first:
            assert first.convert("RGB").getpixel((5, 5)) == (255, 0, 0)

    def test_past_the_bound_a_refusing_reader_gets_nothing(self) -> None:
        big = _png(DOCUMENT_OCR_MIN_IMAGE_EDGE * 2, DOCUMENT_OCR_MIN_IMAGE_EDGE * 2)
        data = self._docx(*((f"word/media/image{i}.png", big) for i in range(3)))
        pictures = embedded_images(data, 500, 2, keep_first=False)
        assert pictures.total is None
        assert pictures.pages == []

    def test_past_the_bound_a_waiting_reader_gets_the_first_and_the_exact_count(self) -> None:
        big = _png(DOCUMENT_OCR_MIN_IMAGE_EDGE * 2, DOCUMENT_OCR_MIN_IMAGE_EDGE * 2)
        data = self._docx(*((f"word/media/image{i}.png", big) for i in range(3)))
        pictures = embedded_images(data, 500, 2, keep_first=True)
        assert pictures.total == 3
        assert len(pictures.pages) == 2

    def test_a_document_without_pictures_counts_none(self) -> None:
        assert embedded_images(self._docx(), 500, 2, keep_first=False).total == 0

    def test_the_containers_preview_of_its_first_page_is_no_page(self) -> None:
        """Word keeps a thumbnail of page one in ``docProps``: a copy, never a page to read."""
        big = _png(DOCUMENT_OCR_MIN_IMAGE_EDGE * 2, DOCUMENT_OCR_MIN_IMAGE_EDGE * 2)
        data = self._docx(("docProps/thumbnail.jpeg", big), ("Thumbnails/thumbnail.png", big))
        assert embedded_images(data, 500, 2, keep_first=False).total == 0
