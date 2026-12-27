"""The files a person attached to an e-mail they sent LIA, as the mailbox lists them.

A file is a named part of the message. A picture its BODY shows — a logo in a signature, an
image pasted between two paragraphs — travels inside the ``multipart/related`` that holds
the HTML and is no attached file: read as one, every e-mail of a person whose signature
carries a logo would hand LIA a picture to look at.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.core.exceptions import ConnectorAPIError
from src.domains.lia_mailbox.mailbox import MailFile, attached_files, read_file

pytestmark = pytest.mark.unit


def _part(mime: str, *, filename: str = "", body: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"mimeType": mime, "filename": filename, "body": body or {"size": 0}}


def _holding(mime: str, *parts: dict[str, Any]) -> dict[str, Any]:
    return {"mimeType": mime, "filename": "", "body": {"size": 0}, "parts": list(parts)}


_WORDS = _holding(
    "multipart/alternative", _part("text/plain"), _part("text/html", body={"size": 40})
)
_INVOICE = _part(
    "application/pdf", filename="facture.pdf", body={"attachmentId": "a-1", "size": 1200}
)
_PHOTO = _part("image/jpeg", filename="photo.jpg", body={"attachmentId": "a-2", "size": 90_000})


def test_a_file_attached_to_a_message_is_listed_with_what_downloads_it() -> None:
    payload = _holding("multipart/mixed", _WORDS, _INVOICE)

    assert attached_files(payload) == (
        MailFile(
            filename="facture.pdf", mime_type="application/pdf", size=1200, attachment_id="a-1"
        ),
    )


def test_files_are_listed_in_the_order_the_message_carries_them() -> None:
    payload = _holding("multipart/mixed", _WORDS, _PHOTO, _INVOICE)

    assert [file.filename for file in attached_files(payload)] == ["photo.jpg", "facture.pdf"]


def test_a_small_file_whose_bytes_came_with_the_message_names_no_handle() -> None:
    note = _part("text/plain", filename="note.txt", body={"data": "Ym9uam91cg", "size": 7})

    (file,) = attached_files(_holding("multipart/mixed", _WORDS, note))

    assert (file.filename, file.size, file.attachment_id) == ("note.txt", 7, None)
    # What reads it later: the part's own body, as the provider served it.
    assert file.body == {"data": "Ym9uam91cg", "size": 7}


def test_a_picture_the_body_shows_is_no_attached_file() -> None:
    logo = _part("image/png", filename="logo.png", body={"attachmentId": "a-9", "size": 4000})
    shown = _holding("multipart/related", _part("text/html", body={"size": 40}), logo)
    payload = _holding(
        "multipart/mixed", _holding("multipart/alternative", _part("text/plain"), shown), _INVOICE
    )

    assert [file.filename for file in attached_files(payload)] == ["facture.pdf"]


def test_the_type_of_a_holding_part_is_read_whatever_its_case() -> None:
    logo = _part("image/png", filename="logo.png", body={"attachmentId": "a-9", "size": 4000})
    payload = _holding("Multipart/Related", _part("text/html", body={"size": 40}), logo)

    assert attached_files(payload) == ()


def test_a_message_that_is_only_its_words_carries_no_file() -> None:
    assert attached_files(_WORDS) == ()
    assert attached_files(_part("text/plain", body={"data": "Ym9uam91cg", "size": 7})) == ()
    assert attached_files({}) == ()


@pytest.mark.parametrize("stated", [None, "1200", 12.5, True], ids=repr)
def test_a_size_that_is_no_whole_number_is_none(stated: object) -> None:
    body = {"attachmentId": "a-3"} if stated is None else {"attachmentId": "a-3", "size": stated}
    odd = _part("application/pdf", filename="scan.pdf", body=body)

    (file,) = attached_files(_holding("multipart/mixed", _WORDS, odd))

    # Whoever bounds a file compares its size: only a whole number is one.
    assert file.size is None


# --- the bytes of a file ---------------------------------------------------------------------


class _Mailbox:
    """Serves the files it was given by handle, and records what it was asked."""

    def __init__(self, **served: bytes) -> None:
        self.served = served
        self.asked: list[tuple[str, str]] = []

    async def get_attachment(self, message_id: str, attachment_id: str) -> bytes:
        self.asked.append((message_id, attachment_id))
        return self.served[attachment_id]


async def test_a_file_named_by_a_handle_is_asked_of_the_mailbox() -> None:
    mailbox = _Mailbox(**{"a-1": b"%PDF-1.7 fixture"})
    (file,) = attached_files(_holding("multipart/mixed", _WORDS, _INVOICE))

    assert await read_file(mailbox, "m-1", file) == b"%PDF-1.7 fixture"
    assert mailbox.asked == [("m-1", "a-1")]


async def test_bytes_that_came_with_the_message_are_read_where_they_are() -> None:
    mailbox = _Mailbox()
    note = _part("text/plain", filename="note.txt", body={"data": "Ym9uam91cg", "size": 7})
    (file,) = attached_files(_holding("multipart/mixed", _WORDS, note))

    assert await read_file(mailbox, "m-1", file) == b"bonjour"
    # Nothing to download: the provider is not asked.
    assert mailbox.asked == []


async def test_bytes_that_are_not_the_size_published_are_refused() -> None:
    cut = _part("text/plain", filename="note.txt", body={"data": "Ym9uam91cg", "size": 700})
    (file,) = attached_files(_holding("multipart/mixed", _WORDS, cut))

    with pytest.raises(ConnectorAPIError):
        await read_file(_Mailbox(), "m-1", file)


def test_a_message_attached_as_a_file_is_that_one_file() -> None:
    inner = _holding("multipart/mixed", _part("text/plain"), _INVOICE)
    letter = {
        "mimeType": "message/rfc822",
        "filename": "lettre.eml",
        "body": {"attachmentId": "a-7", "size": 5000},
        "parts": [inner],
    }

    files = attached_files(_holding("multipart/mixed", _WORDS, letter))

    # The attached message IS the file: what it carries inside is not attached twice.
    assert [file.filename for file in files] == ["lettre.eml"]


def test_a_file_attached_inside_a_forwarded_message_is_listed_too() -> None:
    forwarded = _holding("multipart/mixed", _part("text/plain"), _INVOICE)
    payload = _holding("multipart/mixed", _WORDS, _holding("message/rfc822", forwarded))

    assert [file.filename for file in attached_files(payload)] == ["facture.pdf"]
