"""Who wrote a mail, as every model reads it — one annotation (ADR-412).

On 2026-12-08 a proactive discussion read « From: <the owner's own name> » and told the
owner a friend had written to them. These tests hold the one predicate that decides who
wrote a message — the mailbox's own word first, then the sender's address — and what a
model is told of it.
"""

from __future__ import annotations

import pytest

from src.core.annotation_projection import annotation_texts, model_annotations
from src.core.mail_authorship import (
    MAIL_AUTHORSHIP_KEY,
    MailAuthorship,
    mail_authorship,
    mail_authorship_fields,
    mail_authorship_text,
    mail_authorship_view,
)

pytestmark = pytest.mark.unit

_OWN = "robin@example.test"


def _owns(header: str | None) -> bool:
    return bool(header) and _OWN in (header or "").casefold()


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ({"labelIds": ["SENT"], "from": "Someone <x@example.net>"}, MailAuthorship.SENT_BY_OWNER),
        ({"labelIds": ["SENT", "INBOX"], "from": _OWN}, MailAuthorship.SENT_BY_OWNER),
        ({"labelIds": ["DRAFT"], "from": _OWN}, MailAuthorship.OWNER_DRAFT),
        ({"labelIds": ["INBOX"], "from": f"Robin <{_OWN}>"}, MailAuthorship.SENT_BY_OWNER),
        ({"labelIds": ["INBOX", "UNREAD"], "from": "Sam <sam@example.net>"}, None),
        ({"from": "Sam <sam@example.net>"}, None),
        ({"labelIds": "SENT", "from": "Sam <sam@example.net>"}, None),
        ({"labelIds": ["INBOX"]}, None),
    ],
)
def test_the_mailbox_speaks_first_then_the_senders_address(
    message: dict[str, object], expected: MailAuthorship | None
) -> None:
    assert mail_authorship(message, _owns) == expected


def test_a_message_the_person_wrote_is_told_as_theirs() -> None:
    view = mail_authorship_view(MailAuthorship.SENT_BY_OWNER.value)
    text = mail_authorship_text(MailAuthorship.SENT_BY_OWNER.value)

    assert view == {
        "status": "sent_by_owner",
        "summary": "written by the account owner, who sent it",
    }
    assert text == "Written by: the account owner, who sent it"
    assert mail_authorship_fields(MailAuthorship.SENT_BY_OWNER.value) == {
        "written_by": "the account owner, who sent it"
    }


def test_a_draft_is_told_as_never_sent() -> None:
    view = mail_authorship_view(MailAuthorship.OWNER_DRAFT.value)

    assert view is not None and view["status"] == "owner_draft"
    assert "never sent" in view["summary"]


@pytest.mark.parametrize("value", [None, "", "user", 3, {"written_by": "x"}])
def test_anything_else_is_no_annotation(value: object) -> None:
    assert mail_authorship_view(value) is None
    assert mail_authorship_text(value) == ""
    assert mail_authorship_fields(value) == {}


def test_every_model_facing_serializer_projects_it() -> None:
    payload = {"subject": "Hello", MAIL_AUTHORSHIP_KEY: MailAuthorship.SENT_BY_OWNER.value}

    projected = model_annotations(payload)

    assert projected[MAIL_AUTHORSHIP_KEY] == mail_authorship_view(
        MailAuthorship.SENT_BY_OWNER.value
    )
    assert mail_authorship_text(MailAuthorship.SENT_BY_OWNER.value) in annotation_texts(payload)
