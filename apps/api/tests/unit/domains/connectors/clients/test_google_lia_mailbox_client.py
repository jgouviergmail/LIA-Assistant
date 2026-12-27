"""What leaves LIA's own mailbox: one message, to the one address its door hands in.

The real client on an in-memory Gmail (``tests/helpers/gmail_mailbox.py``): it builds its
own request, and what Gmail received is parsed back.
"""

from __future__ import annotations

from email.message import Message
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from src.core.exceptions import ExternalServiceError
from src.domains.connectors.clients.google_lia_mailbox_client import (
    AnsweredMessage,
    OnlyToItsOwner,
    OwnerMail,
)
from tests.helpers.gmail_mailbox import GmailMailbox, OpenMailbox

pytestmark = pytest.mark.unit

USER = uuid4()
OWNER = "paul@example.org"


def _mail(**overrides: object) -> OwnerMail:
    base: dict[str, object] = {
        "to": OWNER,
        "subject": "Courses",
        "html_body": "<p>C'est noté, à demain.</p>",
        "text_body": "C'est noté, à demain.",
        "message_id": "<m1.lia@example.com>",
        "sender": "LIA <lia@example.com>",
    }
    base.update(overrides)
    return OwnerMail(**base)  # type: ignore[arg-type]


def _bodies(message: Message) -> tuple[str, str]:
    text, html = message.get_payload()
    return (
        text.get_payload(decode=True).decode("utf-8"),
        html.get_payload(decode=True).decode("utf-8"),
    )


async def test_a_new_message_leaves_once_to_the_address_it_was_given() -> None:
    mailbox = GmailMailbox()

    async with OpenMailbox(mailbox, USER, MagicMock()) as client:
        answer = await client.send_owner_mail(_mail())

    (message,) = mailbox.sent
    assert (message["To"], message["Subject"]) == (OWNER, "Courses")
    assert message["From"] == "LIA <lia@example.com>"
    assert message["Message-ID"] == "<m1.lia@example.com>"
    # Nobody else is ever written to, and no responder answers it.
    assert message["Cc"] is None and message["Bcc"] is None
    assert message["Auto-Submitted"] == "auto-generated"
    assert message["In-Reply-To"] is None and message["References"] is None
    assert _bodies(message) == ("C'est noté, à demain.", "<p>C'est noté, à demain.</p>")
    assert mailbox.sent_threads == [None]
    assert answer["id"] == "sent-1" and mailbox.calls("send") == 1


async def test_a_reply_goes_in_its_thread_and_names_what_it_answers() -> None:
    mailbox = GmailMailbox()
    answered = AnsweredMessage(
        thread_id="thread-7",
        message_id="<second@mail.example.com>",
        references="<first@mail.example.com>",
    )

    async with OpenMailbox(mailbox, USER, MagicMock()) as client:
        answer = await client.send_owner_mail(_mail(subject="Re: Courses"), answering=answered)

    (message,) = mailbox.sent
    assert message["In-Reply-To"] == "<second@mail.example.com>"
    assert message["References"] == "<first@mail.example.com> <second@mail.example.com>"
    assert message["Auto-Submitted"] == "auto-replied"
    assert (message["To"], message["Subject"]) == (OWNER, "Re: Courses")
    assert mailbox.sent_threads == ["thread-7"] and answer["threadId"] == "thread-7"


async def test_a_reply_to_the_first_message_of_a_thread_names_it_alone() -> None:
    mailbox = GmailMailbox()
    answered = AnsweredMessage(thread_id="t", message_id="<first@mail.example.com>", references="")

    async with OpenMailbox(mailbox, USER, MagicMock()) as client:
        await client.send_owner_mail(_mail(), answering=answered)

    assert mailbox.sent[0]["References"] == "<first@mail.example.com>"


@pytest.mark.parametrize(
    "subject",
    [
        "Courses\r\nBcc: someone@example.net",
        "Courses\nTo: someone@example.net",
        "Courses\r\n\r\n<p>another body</p>",
    ],
)
async def test_a_subject_can_add_no_header_and_no_recipient(subject: str) -> None:
    mailbox = GmailMailbox()

    async with OpenMailbox(mailbox, USER, MagicMock()) as client:
        await client.send_owner_mail(_mail(subject=subject))

    (message,) = mailbox.sent
    assert message["Bcc"] is None and message.get_all("To") == [OWNER]
    assert "\n" not in message["Subject"] and message["Subject"].startswith("Courses ")
    assert _bodies(message)[0] == "C'est noté, à demain."


async def test_a_send_whose_answer_is_lost_is_not_sent_again() -> None:
    mailbox = GmailMailbox()
    mailbox.fail("send", 503, 503, 503)

    async with OpenMailbox(mailbox, USER, MagicMock()) as client:
        with pytest.raises(ExternalServiceError):
            await client.send_owner_mail(_mail())

    # Sending is no act to repeat on doubt: one request, whatever the answer.
    assert mailbox.calls("send") == 1 and mailbox.sent == []


@pytest.mark.parametrize(
    ("method", "arguments"),
    [
        ("send_email", ("someone@example.net", "Objet", "Corps")),
        ("reply_email", ("m1", "Corps")),
        ("forward_email", ("m1", "someone@example.net")),
        ("send_draft", ("d1",)),
    ],
)
async def test_the_mailbox_of_the_person_s_own_senders_refuse_here(
    method: str, arguments: tuple[str, ...]
) -> None:
    mailbox = GmailMailbox()

    async with OpenMailbox(mailbox, USER, MagicMock()) as client:
        with pytest.raises(OnlyToItsOwner):
            await getattr(client, method)(*arguments)

    # Refused before anything is asked of the provider.
    assert mailbox.requests == []
