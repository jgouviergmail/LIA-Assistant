"""Reading a mail attachment: its words, by OCR where they are pictures; a picture by sight.

The bytes of a downloaded attachment are classified by what they ARE (magic
bytes, the header as a fallback), read through the one reading door every
knowledge space uses — a scan's pages transcribed by OCR in the turn, the
first ones under the turn's bound and the rest named (2026-11-26) — and an
image described by the vision slot under a page bound, as is a scan when
reading pictures is switched off. What the tests pin:

- the route is decided on the bytes, never on the sender's word alone;
- the model calls ride the turn's config (the spend is the turn's), refuse an
  answer its provider did not finish (ADR-285 amendment 2026-12-22) and step aside
  under a ceiling refusal (``skipped_quota`` — never « failed »);
- the pages handed to a model are bounded, and a cut is stated.
"""

from __future__ import annotations

import io
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from langchain_core.messages import AIMessage
from PIL import Image

from src.domains.agents.emails import attachment_content as ac
from src.domains.connectors.clients.email_attachments import EmailAttachmentContent
from src.domains.document_ocr.pages import PageImage
from src.domains.document_ocr.transcription import OcrOutcome
from src.domains.rag_spaces import document_reading
from src.domains.rag_spaces.bytes_text import extract_text_from_bytes
from tests.helpers.model_answers import declined, in_blocks, wordless

pytestmark = pytest.mark.unit

#: The account a reading is billed to: an id, as the turn's runtime hands it.
ACCOUNT = "3f6b1c2a-0d4e-4f5a-9b8c-7d6e5f4a3b2c"


def _png(width: int = 64, height: int = 32) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (200, 20, 20)).save(buffer, format="PNG")
    return buffer.getvalue()


def _pdf(text: str | None) -> bytes:
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    if text:
        page.insert_text((72, 72), text)
    else:
        # A scanned page: an image, no text layer.
        page.insert_image(page.rect, stream=_png(60, 85))
    return doc.tobytes()


def _docx(text: str) -> bytes:
    from docx import Document

    buffer = io.BytesIO()
    document = Document()
    document.add_paragraph(text)
    document.save(buffer)
    return buffer.getvalue()


# ============================================================================
# Classification on the bytes
# ============================================================================


def test_mime_is_read_from_the_bytes_before_the_header() -> None:
    assert ac.detect_mime(_png(), "application/octet-stream") == "image/png"
    assert ac.detect_mime(_pdf("x"), "text/plain") == "application/pdf"


def test_mime_falls_back_to_the_header_when_the_bytes_say_nothing() -> None:
    assert ac.detect_mime(b"plain words", "text/plain") == "text/plain"
    assert ac.detect_mime(b"plain words", "") == "application/octet-stream"


@pytest.mark.parametrize(
    ("mime", "route"),
    [
        ("application/pdf", ac.Route.TEXT),
        ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", ac.Route.TEXT),
        ("text/csv", ac.Route.TEXT),
        ("image/png", ac.Route.IMAGE),
        ("image/heic", ac.Route.IMAGE),
        ("application/zip", ac.Route.UNSUPPORTED),
        ("video/mp4", ac.Route.UNSUPPORTED),
    ],
)
def test_route_of_a_mime(mime: str, route: ac.Route) -> None:
    assert ac.route_of(mime) is route


# ============================================================================
# A scan: no text layer, pictures (the text door itself: rag_spaces/test_bytes_text.py)
# ============================================================================


async def test_a_scanned_pdf_has_no_text_layer() -> None:
    data = _pdf(None)
    text = await extract_text_from_bytes(data, "application/pdf", max_inflated_mb=10)
    assert text.strip() == ""


# ============================================================================
# Pages for the vision model
# ============================================================================


async def test_an_image_is_downscaled_to_the_edge_bound() -> None:
    pages = (await ac.render_pages(_png(400, 200), "image/png", max_pages=4, max_edge=100)).pages
    assert len(pages) == 1
    with Image.open(io.BytesIO(pages[0])) as img:
        assert max(img.size) == 100


async def test_pdf_pages_are_bounded() -> None:
    import pymupdf

    doc = pymupdf.open()
    for _ in range(5):
        doc.new_page()
    data = doc.tobytes()
    pages = (await ac.render_pages(data, "application/pdf", max_pages=2, max_edge=400)).pages
    assert len(pages) == 2
    with Image.open(io.BytesIO(pages[0])) as img:
        assert img.format == "PNG"


async def test_a_giant_pdf_page_is_rasterised_under_a_pixel_bound() -> None:
    """The bound applies BEFORE the raster, not only to the PNG handed to the model.

    A page of 14 400 pt (200 inches) a side at the nominal render scale would
    allocate a 28 800 px square pixmap — gigabytes — before any downscale.
    """
    import pymupdf

    doc = pymupdf.open()
    doc.new_page(width=14_400, height=14_400)
    data = doc.tobytes()
    seen: list[tuple[int, int]] = []
    original = pymupdf.Page.get_pixmap

    def spy(page, *args, **kwargs):
        pixmap = original(page, *args, **kwargs)
        seen.append((pixmap.width, pixmap.height))
        return pixmap

    with patch.object(pymupdf.Page, "get_pixmap", spy):
        pages = (await ac.render_pages(data, "application/pdf", max_pages=1, max_edge=400)).pages
    assert len(pages) == 1
    assert max(seen[0]) <= 2 * 400


# ============================================================================
# The vision reading
# ============================================================================


def _fake_llm(text: str, *, truncated: bool = False) -> MagicMock:
    metadata = {"finish_reason": "length"} if truncated else {"finish_reason": "stop"}
    return AIMessage(content=text, response_metadata=metadata)


async def test_vision_reading_rides_the_turn_config_and_returns_the_text() -> None:
    invoke = AsyncMock(return_value=_fake_llm("An invoice of 120 EUR dated 3 May."))
    config = {"callbacks": ["tracker"]}
    with (
        patch.object(ac, "invoke_with_instrumentation", invoke),
        patch.object(ac, "get_llm", return_value=MagicMock()),
        patch.object(ac, "spend_blocked", AsyncMock(return_value=False)),
    ):
        reading = await ac.describe_with_vision(
            ac.RenderedPages([_png()], 1),
            question="what is it?",
            language="fr",
            user_id=ACCOUNT,
            config=config,
        )
    assert reading.outcome == "ok"
    assert reading.text == "An invoice of 120 EUR dated 3 May."
    kwargs = invoke.await_args.kwargs
    assert kwargs["config"] is config and kwargs["user_id"] == ACCOUNT
    message = kwargs["messages"][0]
    kinds = [block["type"] for block in message.content]
    assert kinds == ["text", "image_url"]
    assert "what is it?" in message.content[0]["text"]


async def test_vision_reading_refuses_a_truncated_answer() -> None:
    invoke = AsyncMock(return_value=_fake_llm("cut", truncated=True))
    with (
        patch.object(ac, "invoke_with_instrumentation", invoke),
        patch.object(ac, "get_llm", return_value=MagicMock()),
        patch.object(ac, "spend_blocked", AsyncMock(return_value=False)),
    ):
        reading = await ac.describe_with_vision(
            ac.RenderedPages([_png()], 1),
            question=None,
            language="en",
            user_id=ACCOUNT,
            config=None,
        )
    assert reading.outcome == "truncated"
    assert reading.text == ""


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        # A model that always thinks: its words, never the blocks around them.
        (in_blocks("An invoice of 120 EUR."), ac.VisionReading("ok", "An invoice of 120 EUR.")),
        # What it wrote before its provider stopped it is no description of the picture.
        (declined("An invoice of"), ac.VisionReading("failed")),
        (wordless(), ac.VisionReading("empty")),
    ],
    ids=["in-blocks", "declined", "wordless"],
)
async def test_vision_reading_is_the_words_of_a_finished_answer(
    reply: AIMessage, expected: ac.VisionReading
) -> None:
    with (
        patch.object(ac, "invoke_with_instrumentation", AsyncMock(return_value=reply)),
        patch.object(ac, "get_llm", return_value=MagicMock()),
        patch.object(ac, "spend_blocked", AsyncMock(return_value=False)),
    ):
        reading = await ac.describe_with_vision(
            ac.RenderedPages([_png()], 1),
            question=None,
            language="en",
            user_id=ACCOUNT,
            config=None,
        )
    assert reading == expected


async def test_vision_reading_steps_aside_under_a_ceiling_refusal() -> None:
    invoke = AsyncMock()
    with (
        patch.object(ac, "invoke_with_instrumentation", invoke),
        patch.object(ac, "spend_blocked", AsyncMock(return_value=True)),
    ):
        reading = await ac.describe_with_vision(
            ac.RenderedPages([_png()], 1),
            question=None,
            language="en",
            user_id=ACCOUNT,
            config=None,
        )
    assert reading.outcome == "skipped_quota"
    invoke.assert_not_awaited()


# ============================================================================
# The orchestration: one attachment in, one reading out
# ============================================================================


async def test_read_attachment_serves_the_text_of_a_document() -> None:
    content = EmailAttachmentContent("notes.docx", ac.DOCX_MIME, _docx("the agenda for monday"))
    reading = await ac.read_attachment(
        content,
        question=None,
        language="en",
        user_id=ACCOUNT,
        config=None,
        max_pages=4,
        max_edge=800,
    )
    assert reading.route is ac.Route.TEXT
    assert reading.outcome == "ok"
    assert "the agenda for monday" in reading.text
    assert reading.mime_type == ac.DOCX_MIME


class _Ocr:
    """The OCR slot's double at the door's seam: a transcription per page sent."""

    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    async def __call__(self, pages: list[PageImage], **kwargs: object) -> OcrOutcome:
        self.calls.append({"pages": [page.number for page in pages], **kwargs})
        return OcrOutcome(texts={page.number: f"Receipt page {page.number}" for page in pages})


async def test_read_attachment_transcribes_a_scanned_pdf_by_ocr_in_the_turn() -> None:
    """A scan's words are transcribed on the turn's config, billed to the account."""
    content = EmailAttachmentContent("scan.pdf", "application/pdf", _pdf(None))
    ocr = _Ocr()
    config = {"callbacks": ["tracker"]}
    with patch.object(document_reading, "transcribe_pages", ocr):
        reading = await ac.read_attachment(
            content,
            question="amount?",
            language="en",
            user_id=ACCOUNT,
            config=config,
            max_pages=4,
            max_edge=800,
        )
    assert reading.route is ac.Route.TEXT
    assert reading.outcome == "ok"
    assert reading.text == "Receipt page 1"
    assert (reading.pages_read, reading.pages_total) == (1, 1)
    (call,) = ocr.calls
    assert call["config"] is config
    assert str(call["user_id"]) == ACCOUNT


async def test_a_long_scan_is_read_to_the_turns_bound_and_the_rest_named() -> None:
    import pymupdf

    doc = pymupdf.open()
    for _ in range(5):
        page = doc.new_page()
        page.insert_image(page.rect, stream=_png(60, 85))
    content = EmailAttachmentContent("scan.pdf", "application/pdf", doc.tobytes())
    ocr = _Ocr()
    with (
        patch.object(document_reading, "transcribe_pages", ocr),
        patch.object(ac.settings, "document_ocr_turn_max_pages", 2),
    ):
        reading = await ac.read_attachment(
            content,
            question=None,
            language="en",
            user_id=ACCOUNT,
            config=None,
            max_pages=4,
            max_edge=800,
        )
    assert ocr.calls[0]["pages"] == [1, 2]
    assert (reading.pages_read, reading.pages_total) == (2, 5)
    assert reading.text.endswith(
        "[Pages 3-5: not read in this reading. Their words are pictures, and only the first "
        "2 pages of pictures are read at a time.]"
    )


async def test_read_attachment_sees_a_scan_by_vision_when_ocr_is_switched_off() -> None:
    content = EmailAttachmentContent("scan.pdf", "application/pdf", _pdf(None))
    vision = AsyncMock(return_value=ac.VisionReading(outcome="ok", text="A stamped receipt."))
    with (
        patch.object(ac, "describe_with_vision", vision),
        patch.object(document_reading.settings, "document_ocr_enabled", False),
    ):
        reading = await ac.read_attachment(
            content,
            question="amount?",
            language="en",
            user_id=ACCOUNT,
            config=None,
            max_pages=4,
            max_edge=800,
        )
    assert reading.route is ac.Route.VISION
    assert reading.text == "A stamped receipt."
    assert vision.await_args.kwargs["question"] == "amount?"


async def test_read_attachment_refuses_an_unsupported_type() -> None:
    content = EmailAttachmentContent("archive.zip", "application/zip", b"PK\x03\x04" + b"\x00" * 30)
    reading = await ac.read_attachment(
        content,
        question=None,
        language="en",
        user_id=ACCOUNT,
        config=None,
        max_pages=4,
        max_edge=800,
    )
    assert reading.route is ac.Route.UNSUPPORTED
    assert reading.outcome == "unsupported"


async def test_a_heic_attachment_is_a_picture_the_vision_slot_can_see() -> None:
    """An iPhone photo (HEIC) routes to vision and renders to a PNG page."""
    from src.infrastructure.media.heif import ensure_heif_support

    ensure_heif_support()
    buffer = io.BytesIO()
    Image.new("RGB", (64, 48), (10, 120, 200)).save(buffer, format="HEIF")
    data = buffer.getvalue()

    mime = ac.detect_mime(data, "application/octet-stream")
    assert ac.route_of(mime) is ac.Route.IMAGE
    pages = (await ac.render_pages(data, mime, max_pages=1, max_edge=32)).pages
    with Image.open(io.BytesIO(pages[0])) as img:
        assert img.format == "PNG"
        assert max(img.size) <= 32


async def test_a_cut_page_set_is_stated_to_the_model_and_to_the_loop() -> None:
    """Six pages under a bound of two: the vision message says « 2 of 6 » so the
    model claims no completeness, and the reading carries both counts."""
    import pymupdf

    doc = pymupdf.open()
    for index in range(6):
        page = doc.new_page()
        page.insert_image(page.rect, stream=_png(60, 85))
        del index
    content = EmailAttachmentContent("scan.pdf", "application/pdf", doc.tobytes())
    invoke = AsyncMock(return_value=_fake_llm("Page 1: a receipt. Page 2: a receipt."))
    with (
        patch.object(ac, "invoke_with_instrumentation", invoke),
        patch.object(ac, "get_llm", return_value=MagicMock()),
        patch.object(ac, "spend_blocked", AsyncMock(return_value=False)),
        patch.object(document_reading.settings, "document_ocr_enabled", False),
    ):
        reading = await ac.read_attachment(
            content,
            question=None,
            language="en",
            user_id=ACCOUNT,
            config=None,
            max_pages=2,
            max_edge=200,
        )
    assert reading.route is ac.Route.VISION
    assert (reading.pages_read, reading.pages_total) == (2, 6)
    prompt = invoke.await_args.kwargs["messages"][0].content[0]["text"]
    assert "2" in prompt and "6" in prompt and "first 2" in prompt
    # A set shown whole says nothing about a cut.
    invoke.reset_mock()
    with (
        patch.object(ac, "invoke_with_instrumentation", invoke),
        patch.object(ac, "get_llm", return_value=MagicMock()),
        patch.object(ac, "spend_blocked", AsyncMock(return_value=False)),
        patch.object(document_reading.settings, "document_ocr_enabled", False),
    ):
        whole = await ac.read_attachment(
            content,
            question=None,
            language="en",
            user_id=ACCOUNT,
            config=None,
            max_pages=8,
            max_edge=200,
        )
    assert (whole.pages_read, whole.pages_total) == (6, 6)
    assert "first 6" not in invoke.await_args.kwargs["messages"][0].content[0]["text"]
