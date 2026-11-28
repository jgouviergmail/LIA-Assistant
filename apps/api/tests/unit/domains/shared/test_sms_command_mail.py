"""The command e-mail the iPhone obeys, and the one predicate keeping LIA from reading it back.

Spec 2026-11-18, § 5.1 and § 5.5: the subject is the code, exactly; the first body line is the
recipient in E.164; the following lines are the text, kept as written; a message whose whole
subject is code-shaped, with one sender, one recipient and nobody copied, is a command e-mail,
whatever code it carries and whichever of the person's addresses it went to.
"""

from __future__ import annotations

import email
from email import policy
from email.mime.text import MIMEText

import pytest

from src.core.constants import SMS_SEND_CODE_LENGTH
from src.domains.shared.sms_command_mail import (
    command_body,
    is_code_shaped,
    is_sms_command_message,
    mint_code,
    sms_text,
    without_sms_commands,
)

pytestmark = pytest.mark.unit

_ME = "Jeanne <jeanne@example.org>"


def test_a_minted_code_is_long_alphanumeric_and_never_repeats() -> None:
    codes = {mint_code() for _ in range(200)}
    assert len(codes) == 200
    assert all(
        len(code) == SMS_SEND_CODE_LENGTH and code.isalnum() and code.isascii() for code in codes
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Coucou", "Coucou"),
        ("Ligne 1\r\nLigne 2\rLigne 3\n", "Ligne 1\nLigne 2\nLigne 3"),
        ("  indenté\n\n\npuis vide", "  indenté\n\n\npuis vide"),
        ("Emoji 😀 👍🏽 et RTL مرحبا", "Emoji 😀 👍🏽 et RTL مرحبا"),
        ("From the start\nFrom another", "From the start\nFrom another"),
    ],
    ids=["plain", "line-endings", "blank-lines", "emoji-rtl", "from-lines"],
)
def test_the_text_keeps_what_was_written(text: str, expected: str) -> None:
    assert sms_text(text) == expected


@pytest.mark.parametrize(
    "text", ["", "   \n\t ", "Bip\x07", "Nul\x00"], ids=["empty", "blank", "bell", "nul"]
)
def test_a_text_with_nothing_or_a_control_character_is_refused(text: str) -> None:
    with pytest.raises(ValueError):
        sms_text(text)


def test_the_body_survives_a_real_mime_round_trip() -> None:
    text = sms_text("Rendez-vous à 10h30 😀\nFrom the station\n  ok")
    body = command_body("+33612345678", text)
    mime = MIMEText(body, "plain", "utf-8")
    mime["Subject"] = "A" * SMS_SEND_CODE_LENGTH
    parsed = email.message_from_bytes(mime.as_bytes(), policy=policy.default)
    content = parsed.get_content().replace("\r\n", "\n")
    line, rest = content.split("\n", 1)
    assert line == "+33612345678"
    assert rest.rstrip("\n") == text
    assert parsed["Subject"] == "A" * SMS_SEND_CODE_LENGTH


def test_only_a_whole_code_shaped_subject_is_a_code() -> None:
    assert is_code_shaped(mint_code())
    assert not is_code_shaped("Re: " + mint_code())
    assert not is_code_shaped(mint_code()[:-1])
    assert not is_code_shaped(mint_code()[:-1] + "-")


def test_a_self_addressed_code_shaped_message_is_a_command() -> None:
    message = {"subject": mint_code(), "from": _ME, "to": "jeanne@example.org"}
    assert is_sms_command_message(message)


@pytest.mark.parametrize(
    "message",
    [
        # Sent to the address the person chose for their iPhone: the copy in the mailbox's
        # « Sent » folder, from the mailbox to that other address.
        {"subject": mint_code(), "from": _ME, "to": "Jeanne <jeanne.phone@outlook.example>"},
        # The same e-mail as the chosen mailbox receives it, should it become LIA's mailbox.
        {
            "subject": mint_code(),
            "from": "jeanne@example.org",
            "to": "jeanne.phone@outlook.example",
        },
    ],
    ids=["sent-to-the-chosen-address", "received-there"],
)
def test_a_command_sent_to_another_address_of_the_person_is_a_command(
    message: dict[str, str],
) -> None:
    # Which addresses are the person's is not readable from a message: the shape decides — a
    # whole code for subject, one sender, one recipient, nobody copied.
    assert is_sms_command_message(message)


@pytest.mark.parametrize(
    "message",
    [
        {"subject": "Hello", "from": _ME, "to": _ME},
        {"subject": mint_code(), "from": _ME, "to": f"{_ME}, paul@example.org"},
        {"subject": mint_code(), "from": _ME, "to": _ME, "cc": "paul@example.org"},
        {"subject": mint_code(), "from": _ME, "to": ""},
        {"subject": mint_code(), "from": "", "to": _ME},
        {"subject": mint_code(), "from": "not an address", "to": _ME},
        {},
    ],
    ids=[
        "ordinary-subject",
        "two-recipients",
        "someone-copied",
        "no-recipient",
        "no-sender",
        "unreadable-sender",
        "empty",
    ],
)
def test_anything_else_is_ordinary_mail(message: dict[str, str]) -> None:
    assert not is_sms_command_message(message)


def test_a_page_keeps_its_order_and_counts_what_it_set_aside() -> None:
    command = {"id": "c", "subject": mint_code(), "from": _ME, "to": "jeanne@example.org"}
    first = {"id": "a", "subject": "Lunch?", "from": "Paul <paul@example.org>", "to": _ME}
    note = {"id": "n", "subject": "Note to self", "from": _ME, "to": _ME}
    kept, dropped = without_sms_commands([first, command, note, command])
    assert [message["id"] for message in kept] == ["a", "n"] and dropped == 2
