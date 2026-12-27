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
    owner_received,
    owner_sent,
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


_SAM = "Sam <sam@example.net>"


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        # Gmail keeps ONE message, labelled both ways (measured in production, 2026-12-26).
        ({"labelIds": ["SENT", "INBOX"], "from": _OWN, "to": _OWN}, MailAuthorship.SENT_TO_SELF),
        # Outlook and iCloud keep a copy in the inbox, which no folder marks sent.
        (
            {"labelIds": ["INBOX"], "from": f"Robin <{_OWN}>", "to": f"Robin <{_OWN}>"},
            MailAuthorship.SENT_TO_SELF,
        ),
        # Among other recipients, or copied, the person still received it.
        (
            {"labelIds": ["SENT"], "from": _OWN, "to": f"{_SAM}, {_OWN}"},
            MailAuthorship.SENT_TO_SELF,
        ),
        ({"labelIds": ["SENT"], "from": _OWN, "to": _SAM, "cc": _OWN}, MailAuthorship.SENT_TO_SELF),
        (
            {"labelIds": ["SENT"], "from": _OWN, "to": _SAM, "bcc": _OWN},
            MailAuthorship.SENT_TO_SELF,
        ),
        # Sent to others alone: theirs, never received.
        ({"labelIds": ["SENT"], "from": _OWN, "to": _SAM}, MailAuthorship.SENT_BY_OWNER),
        # A draft is never sent, whoever it names.
        ({"labelIds": ["DRAFT"], "from": _OWN, "to": _OWN}, MailAuthorship.OWNER_DRAFT),
        # Someone else wrote to the person: no annotation.
        ({"labelIds": ["INBOX"], "from": _SAM, "to": _OWN}, None),
    ],
)
def test_a_message_the_person_sent_to_themselves_is_also_one_they_received(
    message: dict[str, object], expected: MailAuthorship | None
) -> None:
    """On 2026-12-26 « my 5 latest received e-mails » showed 4: the fifth was a note the
    owner had sent themself, told as « written by the account owner, who sent it » and
    nothing more, so the answer left it out of what they had received."""
    assert mail_authorship(message, _owns) == expected


def test_a_message_sent_to_themselves_is_told_as_received_too() -> None:
    view = mail_authorship_view(MailAuthorship.SENT_TO_SELF.value)

    said = (
        "the account owner, who sent it to themselves: e-mail they received in their own"
        " inbox, counted with their received mail"
    )
    assert view == {"status": "sent_to_self", "summary": f"written by {said}"}
    assert mail_authorship_text(MailAuthorship.SENT_TO_SELF.value) == f"Written by: {said}"
    assert mail_authorship_fields(MailAuthorship.SENT_TO_SELF.value) == {"written_by": said}


@pytest.mark.parametrize(
    ("authorship", "sent", "received"),
    [
        (None, False, True),
        (MailAuthorship.SENT_TO_SELF, True, True),
        (MailAuthorship.SENT_BY_OWNER, True, False),
        (MailAuthorship.OWNER_DRAFT, False, False),
    ],
)
def test_which_side_each_authorship_is_on(
    authorship: MailAuthorship | None, sent: bool, received: bool
) -> None:
    """Sending and receiving are two facts: a note to oneself is both."""
    assert owner_sent(authorship) is sent
    assert owner_received(authorship) is received


def test_every_authorship_is_worded() -> None:
    """A member with no words would raise on its first projection."""
    for authorship in MailAuthorship:
        assert mail_authorship_view(authorship.value) is not None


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
