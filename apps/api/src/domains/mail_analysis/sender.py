"""Who sent a mail, and what is known of them — the sender's part of a brief's context.

The sender is known by their ADDRESS (``identify``): the address book read once per run
(``address_book``, the same cached book the e-mail recipients' suggestions read), an address
matched exactly. A NAME is what anyone may write in a header: a known name from an address that
is not on that person's card is said as such (``name_only``) and never read as that person —
their open commitments and meetings would make an impersonation look familiar. The reader
writing to themselves is no sender to brief on.

What is known of a contact is the relationship overview (``relations/overview``, ADR-269), read
under the brief's own scope: the relationship's local half, its memories, the contact card and
the meetings shared — never the mail searches (up to nine provider calls, and the conversation
the mail belongs to is read apart) nor the private SMS, which only an explicit selection opens.
A source that could not be read says so (ADR-292): ``unavailable`` is never « nothing on record ».
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
from email.utils import parseaddr
from typing import Any, Final, Literal
from uuid import UUID

import structlog

from src.core.constants import MAIL_ANALYSIS_CONTEXT_TIMEOUT_SECONDS, MAIL_ANALYSIS_SENDER_ITEMS_MAX
from src.domains.connectors.clients.contact_directory import ContactDirectory
from src.domains.mail_analysis.sources import SourceStatus
from src.domains.relations.overview.evidence import build_overview_evidence, overview_payload
from src.domains.relations.overview_scope import OverviewSection, RelationOverviewScope
from src.domains.shared.text_normalization import fold_email, fold_name

logger = structlog.get_logger(__name__)

SenderKind = Literal["contact", "name_only", "reader", "unknown"]

#: What a brief may read of a contact (see the module).
SENDER_SCOPE: Final = RelationOverviewScope(
    sections=[
        OverviewSection.OPEN_LOOPS,
        OverviewSection.CALLS,
        OverviewSection.PEER_MESSAGES,
        OverviewSection.MEMORIES,
        OverviewSection.CONTACT,
        OverviewSection.EVENTS,
    ],
    max_items=MAIL_ANALYSIS_SENDER_ITEMS_MAX,
)


@dataclass(frozen=True, slots=True)
class MailSender:
    """Who a mail's sender is to the reader.

    Attributes:
        kind: A contact known by this address; a contact's name from another address; the
            reader; or nobody on record.
        name: The contact's name as the book holds it (``contact``, ``name_only``).
    """

    kind: SenderKind
    name: str = ""


@dataclass(frozen=True, slots=True)
class AddressBook:
    """The address book, as a sender is recognised in it.

    Attributes:
        by_address: Each address, folded, and its contact's name.
        by_name: Each contact's name, folded, and the name as the book holds it.
    """

    by_address: Mapping[str, str]
    by_name: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class SenderContext:
    """What a brief is told of the sender, and why it is told that.

    Attributes:
        status: The source's outcome (``SourceStatus``).
        sender: Who they are to the reader.
        payload: The relationship overview, for a contact about whom something is on record.
        unavailable: The overview's sections that could not be read.
    """

    status: SourceStatus
    sender: MailSender
    payload: Mapping[str, Any] | None = None
    unavailable: tuple[str, ...] = ()


def _name_of(person: Mapping[str, Any]) -> str:
    names = person.get("names") or []
    first = names[0] if names and isinstance(names[0], Mapping) else {}
    name = str(first.get("displayName") or "").strip() or " ".join(
        str(first.get(part) or "").strip() for part in ("givenName", "familyName")
    )
    return " ".join(name.split())


def address_book(directory: ContactDirectory) -> AddressBook:
    """The book a sender is recognised in, from the directory: a contact needs a name.

    Args:
        directory: The account's contacts (``contact_directory``, compact People shape).

    Returns:
        The addresses and the names of the contacts that carry a name.
    """
    by_address: dict[str, str] = {}
    by_name: dict[str, str] = {}
    for person in directory.persons:
        name = _name_of(person)
        if not name:
            continue
        by_name.setdefault(fold_name(name), name)
        for entry in person.get("emailAddresses") or []:
            address = fold_email(str(entry.get("value") or ""))
            if "@" in address:
                by_address.setdefault(address, name)
    return AddressBook(by_address=by_address, by_name=by_name)


def identify(header: str, book: AddressBook, own_address: str) -> MailSender:
    """Who a ``From`` header is to the reader: by its address, a name alone being only a name.

    Args:
        header: The ``From`` header as written.
        book: The address book.
        own_address: The address of the mailbox the mail arrived in.

    Returns:
        The sender.
    """
    display, address = parseaddr(header)
    # One folding of an address, the one that never merges two mailboxes (``fold_email``).
    folded = fold_email(address)
    if folded and folded == fold_email(own_address):
        return MailSender("reader")
    known = book.by_address.get(folded)
    if known is not None:
        return MailSender("contact", known)
    named = book.by_name.get(fold_name(" ".join(display.split()))) if display.strip() else None
    return MailSender("name_only", named) if named is not None else MailSender("unknown")


def _carries_anything(blocks: Mapping[str, Any], *, is_peer: bool) -> bool:
    """Whether the overview holds something about the person: an item, a card, a connection."""
    return is_peer or any(isinstance(value, list | dict) and value for value in blocks.values())


async def read_sender(
    user_id: UUID, sender: MailSender, book_status: SourceStatus
) -> SenderContext:
    """What a brief is told of the sender (see the module).

    Args:
        user_id: The reader.
        sender: Who they are (:func:`identify`).
        book_status: How the address book read went: a book not connected or unreadable
            tells nothing of anyone.

    Returns:
        The sender's part of the context. Never raises for a source that failed.
    """
    if book_status in ("disabled", "unavailable"):
        return SenderContext(book_status, sender)
    if sender.kind == "name_only":
        return SenderContext("used", sender)
    if sender.kind != "contact":
        return SenderContext("empty", sender)
    try:
        async with asyncio.timeout(MAIL_ANALYSIS_CONTEXT_TIMEOUT_SECONDS):
            evidence = await build_overview_evidence(user_id, sender.name, SENDER_SCOPE)
    except Exception as failure:  # noqa: BLE001 — a source that failed is said, never a crash
        logger.warning("mail_analysis_sender_unread", error_type=type(failure).__name__)
        return SenderContext("unavailable", sender)
    unavailable = tuple(evidence.unavailable)
    if not _carries_anything(evidence.blocks, is_peer=evidence.detail.is_peer):
        return SenderContext("empty", sender, unavailable=unavailable)
    return SenderContext("used", sender, overview_payload(evidence), unavailable)


__all__ = [
    "SENDER_SCOPE",
    "AddressBook",
    "MailSender",
    "SenderContext",
    "SenderKind",
    "address_book",
    "identify",
    "read_sender",
]
