"""The command e-mail the person's iPhone obeys to send an SMS (spec 2026-11-18, § 5.1, § 5.5).

LIA hands an SMS to the iPhone as an e-mail the active mail connector sends to the address the
iPhone receives (its own, or another the person proved theirs): the subject is the account's
sending code, exactly; the first body line is the recipient in E.164; the following lines are
the text, kept as the person wrote it. The iPhone's automation checks the code, reads the two
parts and sends the message.

The same shape is what LIA's mail readers must NOT read back (the code would reach a model, the
text a writing style, the delta a paid wake): ``is_sms_command_message`` is the one predicate,
in the shared kernel because connectors, the heartbeat, Radio and the agents import it. It
reads no database, so a retired code stays excluded and a failed read lets nothing through.
"""

from __future__ import annotations

import re
import secrets
import string
from collections.abc import Iterable, Mapping
from typing import Any, Final

from src.core.constants import SMS_SEND_CODE_LENGTH
from src.infrastructure.email.recipients import parse_recipients

_CODE_ALPHABET: Final = string.ascii_letters + string.digits
_CODE_SHAPE: Final = re.compile(rf"[A-Za-z0-9]{{{SMS_SEND_CODE_LENGTH}}}")
#: Control characters a text message never carries (the line break is the one kept).
_CONTROL: Final = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def mint_code() -> str:
    """A new sending code: ``SMS_SEND_CODE_LENGTH`` ASCII letters and digits, from ``secrets``."""
    return "".join(secrets.choice(_CODE_ALPHABET) for _ in range(SMS_SEND_CODE_LENGTH))


def is_code_shaped(subject: str) -> bool:
    """Whether a WHOLE subject reads as a sending code (a prefix or a missing letter never does)."""
    return _CODE_SHAPE.fullmatch(subject) is not None


def sms_text(text: str) -> str:
    """The text of an SMS as it leaves: line breaks kept, trailing ones dropped.

    Args:
        text: What the person (or LIA's writer) wrote.

    Returns:
        The text with ``\\r\\n`` and ``\\r`` as ``\\n`` and no trailing line break.

    Raises:
        ValueError: The text is empty once trimmed, or carries a control character.
    """
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").rstrip("\n")
    if not normalized.strip():
        raise ValueError("sms_text_empty")
    if _CONTROL.search(normalized):
        raise ValueError("sms_text_control_character")
    return normalized


def command_body(line: str, text: str) -> str:
    """The command e-mail's body: the recipient's E.164 line, then the text."""
    return f"{line}\n{text}"


def _addresses(field: object) -> set[str]:
    """The addresses a header field names, folded; empty when it names none readably."""
    if not isinstance(field, str) or not field.strip():
        return set()
    try:
        return {address.casefold() for _, address in parse_recipients(field)}
    except ValueError:
        return set()


def is_sms_command_message(message: Mapping[str, Any]) -> bool:
    """Whether a listed mail is one of LIA's command e-mails, to be left unread by LIA.

    A command e-mail goes from the person's mailbox to ONE address their iPhone receives: the
    mailbox's own, or another they proved theirs (Settings › SMS). Which addresses are the
    person's cannot be read from a message, so its shape decides: the copy in « Sent », the one
    received, and one received after the person moved LIA to the other mailbox all match.

    Args:
        message: A message in the provider-neutral vocabulary (``subject``, ``from``, ``to``,
            ``cc``).

    Returns:
        True when the whole subject reads as a sending code — the current code or a retired one
        alike — with one sender, one recipient and nobody copied.
    """
    subject = message.get("subject")
    if not isinstance(subject, str) or not is_code_shaped(subject.strip()):
        return False
    return (
        len(_addresses(message.get("from"))) == 1
        and len(_addresses(message.get("to"))) == 1
        and not _addresses(message.get("cc"))
    )


def without_sms_commands[M: Mapping[str, Any]](messages: Iterable[M]) -> tuple[list[M], int]:
    """The messages LIA may read, and how many of its own command e-mails were left out.

    Args:
        messages: Listed or fetched messages, in the provider-neutral vocabulary.

    Returns:
        The others, in their order, and the count of command e-mails set aside — a page that
        lost some says so or fills itself past them (ADR-185).
    """
    kept: list[M] = []
    dropped = 0
    for message in messages:
        if is_sms_command_message(message):
            dropped += 1
        else:
            kept.append(message)
    return kept, dropped
