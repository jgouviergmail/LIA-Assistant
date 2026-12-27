"""What the inbox holds, read cheaply: the ids since the start line, then the headers of the new.

The analysis reconciles its rows with the inbox at every read of the mailbox (``sync``). The
ids come from the client's listing of ids alone (``list_message_refs``: one request per page
of the provider's own size, no message read), drained newest first up to the analysis' bound
— a cut is said, never hidden. Only a mail the rows do not know yet is read, at the metadata
level, fresh, a few at a time: one that cannot be read is counted and left for the next read,
an undated one is dated when it was seen. LIA's own e-mails are recognised by their shape
(``shared/lia_own_mail``: its SMS command e-mails, and what it sent from its own mailbox), so
no model ever reads them. Whether a new mail was answered already is read through the one
door (``connectors.mail_reply_states``, fail-open): a mail the person answered is never sent
to a model.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from email.utils import getaddresses
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import structlog

from src.core.config import settings
from src.core.constants import (
    GMAIL_FORMAT_METADATA,
    MAIL_ANALYSIS_HEADER_READS_CONCURRENCY,
    MAIL_ANALYSIS_SUBJECT_MAX_CHARS,
    MAIL_REFS_PAGE_MAX,
)
from src.core.mail_reply_state import ReplyState
from src.core.mail_vocabulary import instant_of
from src.domains.connectors.clients.mail_conversation import Conversation
from src.domains.connectors.clients.mail_refs import MessageRefsPage
from src.domains.connectors.mail_reply_states import ANSWERED_ALONE, reply_states_of
from src.domains.shared.lia_own_mail import is_lia_traffic

logger = structlog.get_logger(__name__)


class ReplyReader(Protocol):
    """What reading whether mails were answered needs of a mailbox's client."""

    async def conversations_of(
        self, messages: Sequence[Mapping[str, Any]], max_messages: int
    ) -> dict[str, Conversation]: ...


class InboxReader(ReplyReader, Protocol):
    """What the reading needs of a mailbox's client (``EmailClientProtocol``'s part)."""

    async def list_message_refs(
        self, query: str, *, max_results: int, page_token: str | None = None
    ) -> MessageRefsPage: ...

    async def get_message(
        self,
        message_id: str,
        format: str = "full",
        fields: list[str] | None = None,
        use_cache: bool = True,
    ) -> dict[str, Any]: ...


class InboxListingStalledError(RuntimeError):
    """A page announced a next one yet brought no id: the listing cannot be trusted whole."""


@dataclass(frozen=True, slots=True)
class InboxIds:
    """The ids a query lists, newest first, and whether every one was read.

    Attributes:
        ids: The ids, newest first.
        complete: False when the bound cut the listing: the ids past it were not read.
    """

    ids: tuple[str, ...]
    complete: bool


@dataclass(frozen=True, slots=True)
class InboxMail:
    """A mail the rows do not know yet, as its headers say.

    Attributes:
        message_id: The provider's id.
        thread_id: Its conversation's id, when the provider names one.
        received_at: When it arrived (when it was seen, for a mail with no date).
        sender_name: The sender's display name ("" when none was sent).
        sender_address: The sender's address ("" when none could be read).
        subject: Its subject, held to ``MAIL_ANALYSIS_SUBJECT_MAX_CHARS``.
        lia_traffic: One of LIA's own e-mails — an SMS command e-mail, or one it exchanged
            with the person from its own mailbox (``shared/lia_own_mail``): never shown,
            never read by a model.
    """

    message_id: str
    thread_id: str | None
    received_at: datetime
    sender_name: str
    sender_address: str
    subject: str
    lia_traffic: bool


@dataclass(frozen=True, slots=True)
class NewMails:
    """The new mails read, and how many could not be.

    Attributes:
        mails: The mails read, in the order asked.
        unreadable: The ids whose read failed: left unknown, read again next time.
    """

    mails: tuple[InboxMail, ...]
    unreadable: int


async def read_inbox_ids(client: InboxReader, query: str, *, limit: int) -> InboxIds:
    """The ids ``query`` lists, newest first, page after page, at most ``limit``.

    Args:
        client: The mailbox's client.
        query: The listing's query, in the clients' language (``workbench.mail_query``).
        limit: The most ids read.

    Returns:
        The ids, and whether every one the query lists was read.

    Raises:
        InboxListingStalledError: A page announced a next one and brought no new id — a
            provider's glitch, never read as « the inbox holds no more ».
    """
    ids: list[str] = []
    seen: set[str] = set()
    token: str | None = None
    while len(ids) < limit:
        page = await client.list_message_refs(
            query, max_results=min(MAIL_REFS_PAGE_MAX, limit - len(ids)), page_token=token
        )
        fresh = [message_id for message_id in page.ids if message_id not in seen]
        seen.update(fresh)
        room = limit - len(ids)
        ids.extend(fresh[:room])
        if page.next_page_token is None:
            return InboxIds(ids=tuple(ids), complete=len(fresh) <= room)
        if not fresh:
            raise InboxListingStalledError("a page with a next token brought no new id")
        token = page.next_page_token
    return InboxIds(ids=tuple(ids), complete=False)


async def read_new_mails(
    client: InboxReader,
    ids: Sequence[str],
    *,
    now: datetime,
    lia_addresses: frozenset[str],
    concurrency: int = MAIL_ANALYSIS_HEADER_READS_CONCURRENCY,
) -> NewMails:
    """Each of ``ids`` read at the metadata level, fresh, ``concurrency`` at a time.

    Args:
        client: The mailbox's client.
        ids: The mails the rows do not know yet, newest first.
        now: When they were seen (the date of a mail that has none).
        lia_addresses: The addresses of the account's mailbox for LIA
            (``lia_own_mail.lia_addresses_of``); empty when it has none.
        concurrency: The reads in flight at once.

    Returns:
        The mails read, in the order asked, and the count of reads that failed.
    """
    gate = asyncio.Semaphore(concurrency)

    async def _one(message_id: str) -> InboxMail | None:
        async with gate:
            try:
                raw = await client.get_message(
                    message_id, format=GMAIL_FORMAT_METADATA, use_cache=False
                )
            except Exception as error:  # noqa: BLE001 — one mail unread is read again next time
                logger.warning("mail_analysis_mail_unreadable", error_type=type(error).__name__)
                return None
        return _mail(message_id, raw, now, lia_addresses)

    read = await asyncio.gather(*(_one(message_id) for message_id in ids))
    mails = tuple(mail for mail in read if mail is not None)
    return NewMails(mails=mails, unreadable=len(read) - len(mails))


async def read_answers(
    client: InboxReader, mails: Sequence[InboxMail], *, zone: ZoneInfo
) -> dict[str, datetime]:
    """When each of these mails was answered already, for those the one door says were.

    Fail-open, as the door is: a mailbox that cannot tell leaves the mail « not known »,
    analysed like any other — never « unanswered » by guesswork.

    Args:
        client: The mailbox's client.
        mails: The new mails, LIA's own e-mails apart.
        zone: The person's zone (every instant a state carries).

    Returns:
        The instant each answered mail was answered, by provider id.
    """
    refs = [(mail.message_id, mail.thread_id) for mail in mails if not mail.lia_traffic]
    return await answered_of(client, refs, zone=zone)


async def answered_of(
    client: ReplyReader, refs: Sequence[tuple[str, str | None]], *, zone: ZoneInfo
) -> dict[str, datetime]:
    """When each of these mails was answered, for those the one door says were (fail-open).

    The one reading of « was it answered » for the analysis: the new mails of a read
    (:func:`read_answers`), and the rows a panel shows (``panel``).

    Args:
        client: The mailbox's client.
        refs: The mails, by provider id and conversation; a mail with no conversation is not
            asked (nothing could be decided of it).
        zone: The person's zone (every instant a state carries).

    Returns:
        The instant each answered mail was answered, by provider id.
    """
    asked = [{"id": message_id, "threadId": thread} for message_id, thread in refs if thread]
    # The door reads at most its own bound per call: past it, a mail would go unasked.
    bound = max(1, settings.mail_reply_state_max_messages)
    states: dict[str, ReplyState] = {}
    for start in range(0, len(asked), bound):
        page = asked[start : start + bound]
        states.update(
            await reply_states_of(
                client, page, lia_addresses=ANSWERED_ALONE, user_timezone=zone.key
            )
        )
    return {
        message_id: _answered_at(state)
        for message_id, state in states.items()
        if state.status == "answered"
    }


def _answered_at(state: ReplyState) -> datetime:
    """When the answer was given: the reply's own date, else the mailbox's mark, else now."""
    if state.message is not None:
        return state.message.at
    return state.marked_at or state.observed_at


def _mail(
    message_id: str, raw: Mapping[str, Any], now: datetime, lia_addresses: frozenset[str]
) -> InboxMail:
    name, address = _sender(raw.get("from"))
    thread = raw.get("threadId")
    return InboxMail(
        message_id=message_id,
        thread_id=str(thread) if thread else None,
        received_at=instant_of(raw.get("internalDate")) or now,
        sender_name=name,
        sender_address=address,
        subject=str(raw.get("subject") or "")[:MAIL_ANALYSIS_SUBJECT_MAX_CHARS],
        lia_traffic=is_lia_traffic(raw, lia_addresses),
    )


def _sender(header: object) -> tuple[str, str]:
    """The first mailbox of a ``From`` header, read apart (a quoted name may hold a comma)."""
    if not isinstance(header, str) or not header.strip():
        return "", ""
    for name, address in getaddresses([header]):
        if name or address:
            return name, address
    return "", ""
