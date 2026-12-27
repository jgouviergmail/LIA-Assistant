"""What LIA exchanged with the person by e-mail: set aside wherever a model reads their mailbox.

An e-mail LIA sends from its own mailbox (an answer, a question, a notification — spec
2026-12-23) lands in the person's mailbox, which LIA also reads for them: the heartbeat,
the briefing, the inbox analysis, the proactive discussions, the chat's mail tool. What
the person wrote to that mailbox sits in their Sent folder, which some of them read too.
Read there like any mail, LIA would notify the person of its own notification, judge its
own answer as mail to deal with, and bring back as news a request it already served.

Two shapes are LIA's traffic, read from the message alone:

- its ONE sender is the account's mailbox for LIA;
- the person's mailbox files it as sent, and every recipient is that mailbox: what the
  person wrote to LIA alone. A message that also reaches somebody else is mail the person
  sent to them, and stays readable.

The sender is read from a header nothing here proves, and that is why this door only ever
REMOVES: a forged sender hides the forger's own e-mail from LIA and nothing else, where a
label « from LIA » set on the same header would vouch for it. The comparison reads
mailboxes, not spellings (``same_mailbox``).

One rule, :func:`is_lia_traffic`, sets aside this traffic AND LIA's SMS command e-mails
(``sms_command_mail``), so a module filters once and counts once. A module that LISTS the
mailbox never applies it to a page of its own: ``connectors/readable_mail`` does, and reads on
past what it sets aside. :func:`without_lia_traffic` serves messages somebody named (their
ids, a conversation), where nothing stands behind the ones left out.

Which address is LIA's cannot be read from a message. It is read through a PORT its owner
installs at startup (``lia_mailbox`` knows the connector; this kernel imports no domain,
as ``action_sink``): with nothing installed nobody has a mailbox for LIA and nothing is
set aside on a guess — the boot refuses that mute seam (``startup/registries.py``).
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable, Mapping
from typing import Any, Final
from uuid import UUID

from src.core.mail_vocabulary import SENT_LABEL, labels_of
from src.domains.shared.sms_command_mail import is_sms_command_message
from src.infrastructure.email.mailbox_identity import same_mailbox
from src.infrastructure.email.recipients import parse_recipients

__all__ = [
    "LiaAddressReader",
    "install_lia_address_reader",
    "is_lia_traffic",
    "lia_address_reader_is_installed",
    "lia_addresses_of",
    "without_lia_traffic",
]

#: Reads the addresses of an account's mailbox for LIA; empty when it has none.
LiaAddressReader = Callable[[UUID], Awaitable[frozenset[str]]]

#: Every header that names somebody a message reaches.
_RECIPIENT_FIELDS: Final = ("to", "cc", "bcc")

#: The seam before its owner claimed it: nobody has a mailbox for LIA. A unit test starts
#: from it (``tests/unit/conftest.py``): the installed reader reads the database.
_NOBODY: LiaAddressReader | None = None
_reader: LiaAddressReader | None = _NOBODY


def install_lia_address_reader(reader: LiaAddressReader) -> None:
    """Install the reader of an account's mailbox for LIA (its owner, at startup).

    Args:
        reader: Answers the addresses of the account's mailbox for LIA, none when it has
            no such mailbox.
    """
    global _reader  # noqa: PLW0603 — one seam, installed by its owner at startup
    _reader = reader


def lia_address_reader_is_installed() -> bool:
    """Whether the port has its reader: for the boot's guard, never for a caller to branch on."""
    return _reader is not None


async def lia_addresses_of(user_id: UUID) -> frozenset[str]:
    """The addresses of the account's mailbox for LIA.

    Args:
        user_id: The account whose mailbox is being read.

    Returns:
        The addresses LIA writes from for this account; empty when it has no mailbox for
        LIA (then only its SMS command e-mails are its traffic).
    """
    if _reader is None:
        return frozenset()
    return await _reader(user_id)


def _addresses(field: object) -> list[str] | None:
    """The addresses a header names: none for an absent one, None for one nobody can read."""
    if field is None:
        return []
    if not isinstance(field, str):
        return None
    try:
        return [address for _, address in parse_recipients(field)]
    except ValueError:
        return None


def _is_lia(address: str, lia_addresses: frozenset[str]) -> bool:
    return any(same_mailbox(address, lia) for lia in lia_addresses)


def _from_lia(message: Mapping[str, Any], lia_addresses: frozenset[str]) -> bool:
    """Whether the message's one sender is LIA's mailbox."""
    senders = _addresses(message.get("from"))
    return senders is not None and len(senders) == 1 and _is_lia(senders[0], lia_addresses)


def _to_lia_alone(message: Mapping[str, Any], lia_addresses: frozenset[str]) -> bool:
    """Whether the person sent the message to LIA's mailbox and to nobody else."""
    if SENT_LABEL not in labels_of(message):
        return False
    reached: list[str] = []
    for field in _RECIPIENT_FIELDS:
        named = _addresses(message.get(field))
        if named is None:
            # One recipient nobody can read: nobody can say it reached LIA alone.
            return False
        reached.extend(named)
    return bool(reached) and all(_is_lia(address, lia_addresses) for address in reached)


def is_lia_traffic(message: Mapping[str, Any], lia_addresses: frozenset[str]) -> bool:
    """Whether a message of the person's mailbox is one LIA exchanged with them.

    Args:
        message: A message in the provider-neutral vocabulary (``from``, ``to``, ``cc``,
            ``bcc``, ``subject``, ``labelIds``).
        lia_addresses: The addresses of the account's mailbox for LIA
            (:func:`lia_addresses_of`); empty when it has none.

    Returns:
        True for one of LIA's SMS command e-mails, for a message whose one sender is
        LIA's mailbox, and for a message the person sent to that mailbox alone. A message
        with several senders, one that also reaches somebody else, and one whose headers
        cannot be read are the person's mail.
    """
    if is_sms_command_message(message):
        return True
    if not lia_addresses:
        return False
    return _from_lia(message, lia_addresses) or _to_lia_alone(message, lia_addresses)


def without_lia_traffic[M: Mapping[str, Any]](
    messages: Iterable[M], lia_addresses: frozenset[str]
) -> tuple[list[M], int]:
    """The messages a model may read, and how many of LIA's own were left out.

    Args:
        messages: Listed or fetched messages, in the provider-neutral vocabulary.
        lia_addresses: The addresses of the account's mailbox for LIA; empty when it has
            none (only the SMS command e-mails are then set aside).

    Returns:
        The others, in their order, and the count set aside — what LIA exchanged with
        the person by e-mail and its SMS command e-mails together: a page that lost some
        says so or fills itself past them (ADR-185).
    """
    kept: list[M] = []
    set_aside = 0
    for message in messages:
        if is_lia_traffic(message, lia_addresses):
            set_aside += 1
        else:
            kept.append(message)
    return kept, set_aside
