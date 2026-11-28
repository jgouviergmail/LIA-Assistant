"""The text of the first document a mail carries (``mail_analysis.attachment``).

What must hold: the file fetched is the first LISTED one a reader might read — never a picture
the body shows, never one the listing already says is past the bound —, fetched once by its
handle AND its name under the bound; the bytes decide what it is; its text comes back under its
own name, bounded; and whatever refuses (the provider, the bytes, the reader) costs the text,
never the analysis.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field

import pytest

from src.core.constants import (
    MAIL_ANALYSIS_ATTACHMENT_MAX_BYTES,
    MAIL_ANALYSIS_ATTACHMENT_TEXT_MAX_CHARS,
)
from src.core.exceptions import ConnectorAPIError
from src.domains.connectors.clients.email_attachments import (
    EmailAttachmentContent,
    EmailAttachmentNotFoundError,
    EmailAttachmentTooLargeError,
)
from src.domains.mail_analysis.attachment import first_document, read_document
from src.domains.mail_analysis.mail_block import DocumentText
from src.domains.workbench.schemas.mail import MailAttachment

pytestmark = pytest.mark.unit


def _listed(handle: str, name: str, declared: str, size: int | None) -> MailAttachment:
    return MailAttachment(id=handle, filename=name, mime_type=declared, size=size)


def _pdf(text: str | None) -> bytes:
    import pymupdf

    document = pymupdf.open()
    page = document.new_page()
    if text:
        page.insert_text((72, 72), text)
    return bytes(document.tobytes())


def _docx(text: str) -> bytes:
    import docx

    document = docx.Document()
    document.add_paragraph(text)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _png() -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), (200, 20, 20)).save(buffer, format="PNG")
    return buffer.getvalue()


@dataclass
class _Mailbox:
    """A mailbox answering one download, and remembering what it was asked."""

    content: EmailAttachmentContent | None = None
    error: Exception | None = None
    asked: list[tuple[str, str | None, str | None, int | None]] = field(default_factory=list)

    async def download_attachment(
        self,
        message_id: str,
        *,
        attachment_id: str | None = None,
        filename: str | None = None,
        max_bytes: int | None = None,
    ) -> EmailAttachmentContent:
        self.asked.append((message_id, attachment_id, filename, max_bytes))
        if self.error is not None:
            raise self.error
        assert self.content is not None
        return self.content


INVOICE = _listed("0.2", "facture-311.pdf", "application/octet-stream", 50_000)


class TestTheFileFetched:
    def test_the_first_listed_document_past_pictures_and_oversized_files(self) -> None:
        listed = [
            _listed("0.1", "logo.png", "image/png", 4_000),
            _listed(
                "0.5", "brochure.pdf", "application/pdf", MAIL_ANALYSIS_ATTACHMENT_MAX_BYTES + 1
            ),
            INVOICE,
            _listed("0.3", "cgv.pdf", "application/pdf", 10_000),
        ]
        assert first_document(listed) == INVOICE
        # A size the provider does not say refuses nothing: the bytes are checked once fetched.
        unknown = _listed("1", "releve.pdf", "application/pdf", None)
        assert first_document([unknown]) == unknown

    def test_a_mail_carrying_no_document_fetches_nothing(self) -> None:
        listed = [
            _listed("1", "image001.png", "image/png", 2_000),
            _listed("2", "invite.ics", "text/calendar", 900),
            _listed("3", "archive.zip", "application/zip", 9_000),
        ]
        assert first_document(listed) is None
        assert first_document([]) is None


class TestTheTextRead:
    async def test_the_text_of_a_document_comes_under_its_own_name(self) -> None:
        mailbox = _Mailbox(
            EmailAttachmentContent(
                "facture-311.pdf", "application/octet-stream", _pdf("Net a payer 186,00")
            )
        )

        read = await read_document(mailbox, "m-1", INVOICE)

        assert isinstance(read, DocumentText) and read.name == "facture-311.pdf"
        assert "Net a payer 186,00" in read.text
        # Fetched once, by its handle AND its name (a Gmail handle expires), under the bound.
        assert mailbox.asked == [
            ("m-1", "0.2", "facture-311.pdf", MAIL_ANALYSIS_ATTACHMENT_MAX_BYTES)
        ]

    async def test_the_text_kept_is_bounded(self) -> None:
        words = "\n\n".join(f"Ligne {number} : prestation détaillée." for number in range(3_000))
        mailbox = _Mailbox(EmailAttachmentContent("detail.docx", "", _docx(words)))

        read = await read_document(mailbox, "m-1", _listed("1", "detail.docx", "", 40_000))

        assert read is not None and read.text.startswith("Ligne 0 :")
        assert len(read.text) <= MAIL_ANALYSIS_ATTACHMENT_TEXT_MAX_CHARS

    @pytest.mark.parametrize(
        "data",
        [
            pytest.param(_png(), id="a picture named like a document"),
            pytest.param(_pdf(None), id="a scan: no text layer"),
            pytest.param(b"%PDF-1.7\n" + b"\x13" * 64, id="a corrupt document"),
            pytest.param(b"\x00" * (MAIL_ANALYSIS_ATTACHMENT_MAX_BYTES + 1), id="past the bound"),
        ],
    )
    async def test_bytes_that_give_no_text_give_none(self, data: bytes) -> None:
        mailbox = _Mailbox(EmailAttachmentContent("facture-311.pdf", "application/pdf", data))

        assert await read_document(mailbox, "m-1", INVOICE) is None

    @pytest.mark.parametrize(
        "error",
        [
            EmailAttachmentNotFoundError("gone"),
            EmailAttachmentTooLargeError(
                size=9_000_000, max_bytes=MAIL_ANALYSIS_ATTACHMENT_MAX_BYTES
            ),
            ConnectorAPIError("google_gmail", 503, "the provider failed"),
            TimeoutError(),
        ],
        ids=["gone", "too large", "provider", "timeout"],
    )
    async def test_a_refused_download_costs_the_text_never_the_analysis(
        self, error: Exception
    ) -> None:
        assert await read_document(_Mailbox(error=error), "m-1", INVOICE) is None
