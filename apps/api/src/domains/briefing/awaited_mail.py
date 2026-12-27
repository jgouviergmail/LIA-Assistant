"""The mail a routine awaits, wherever the person's mailbox keeps it (ADR-322 amendment 2026-12-27).

« Tell me when Marie replies » is checked against the person's UNREAD mail, in two readings of
one open mailbox:

- the inbox, exactly as the briefing's card reads it: the newest unread messages, whenever
  they arrived;
- every folder but the trash and the spam, for the last ``ROUTINE_MAIL_WATCH_WINDOW_DAYS``: a
  reply that a rule of the person's filed as it arrived, one they archived unread, one that
  newer unread mail hides in the inbox.

The card and the heartbeat tell the inbox alone: what the person put away is not theirs to
announce. A watch names the very mail it waits for, so where the mailbox keeps it is no reason
to stay silent; and the push wake, which reads every arrival, brings the check forward for it.

What decides is ONE predicate, the wake's (``scheduled_actions/mail_watches.is_awaited``). The
search only narrows what is read, where each hit costs a request, and by a whole word: a PART
of a word is found in the inbox and not in filed mail. IMAP searches one folder at a time, so
on iCloud the second reading is the inbox again, further than the first, and a mail a rule
filed there is not seen.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING, Any, Final

import structlog

from src.core.config import settings
from src.core.constants import (
    MAIL_SEARCH_PAGES_MAX,
    ROUTINE_MAIL_WATCH_WINDOW_DAYS,
    ROUTINE_WATCH_MAX_ITEMS,
)
from src.core.time_utils import now_utc
from src.domains.briefing.fetchers import (
    PersonMailbox,
    mail_access_failures,
    open_person_mailbox,
    search_unread_inbox,
)
from src.domains.connectors.readable_mail import search_readable_mail
from src.domains.scheduled_actions.mail_watches import is_awaited
from src.infrastructure.owner_identity_reader import load_owner_identity

if TYPE_CHECKING:
    from src.domains.connectors.clients.protocols import EmailClientProtocol
    from src.domains.users.models import User
    from src.infrastructure.owner_identity import OwnerIdentity

logger = structlog.get_logger(__name__)

_EVERYWHERE: Final = "is:unread in:anywhere -in:trash -in:spam"
_NO_SUBJECT: Final = "(no subject)"
#: A run of plain letters and digits that is a word of its own. One touching an accented
#: letter, an apostrophe or an underscore is a PIECE of a word (« union » of « réunion »):
#: searched, it would exclude the very mail awaited. Plain, because whether iCloud serves a
#: search in UTF-8 is not measured (ADR-287): a watch must not start failing on it.
_PLAIN_WORD: Final = re.compile(
    r"(?<![a-z0-9_'\x80-\U0010ffff])[a-z0-9]+(?![a-z0-9_'\x80-\U0010ffff])"
)
#: Words a mail search obeys instead of looking for them.
_SEARCH_OPERATORS: Final = frozenset({"and", "around", "not", "or"})


@dataclass(frozen=True, slots=True)
class AwaitedMail:
    """One unread mail that answers a watch.

    Attributes:
        identity: What names the mail for good, wherever it is filed since.
        subject: Its subject, as the routine's run is told of it.
    """

    identity: str
    subject: str


async def fetch_awaited_mail(*, user: User, query: str) -> list[AwaitedMail]:
    """The person's unread mail whose subject or sender holds the watch's words.

    Args:
        user: Whose mailbox.
        query: What the routine waits for.

    Returns:
        Each matching mail once, those of the inbox first; nothing for an empty query, which
        opens no mailbox.

    Raises:
        ConnectorNotConfiguredError: The person has no active mail connector.
        ConnectorAccessError: The mailbox could not be opened or reached.
        Exception: Whatever else a client raises when a reading fails. A failure of the
            second reading is raised only when the first found nothing: « no such mail »
            would be a claim about folders nobody read.
    """
    if not query.strip():
        return []
    identity = await load_owner_identity(user.id)
    async with open_person_mailbox(user.id) as mailbox:
        inbox = await search_unread_inbox(mailbox)
        awaited = _matching(mailbox.client, inbox, query)
        try:
            anywhere = await _search_anywhere(mailbox, query, identity)
        except Exception as exc:  # a cancellation is no Exception: it goes through
            if not awaited:
                raise
            logger.warning(
                "awaited_mail_wider_reading_failed",
                user_id=str(user.id),
                error_type=type(exc).__name__,
            )
            anywhere = []
        # A mail both readings found is one fact, at its place in the inbox.
        return list((awaited | _matching(mailbox.client, anywhere, query)).values())


async def _search_anywhere(
    mailbox: PersonMailbox, query: str, identity: OwnerIdentity
) -> list[dict[str, Any]]:
    """The unread mail the person RECEIVED in the last days, whatever folder holds it.

    Where each hit is a request, the search carries a word of the query and reads
    ``ROUTINE_WATCH_MAX_ITEMS`` messages; where one request lists a page whatever its size,
    it carries none and reads the window whole, as many pages as one reading may.
    """
    a_request_per_hit = mailbox.client.SEARCH_HITS_ARE_WHOLE
    since = now_utc() - timedelta(days=ROUTINE_MAIL_WATCH_WINDOW_DAYS)
    word = _plain_word(query) if a_request_per_hit else ""
    with mail_access_failures():
        found = await search_readable_mail(
            mailbox.client,
            f"{_EVERYWHERE} after:{int(since.timestamp())} {word}".rstrip(),
            count=(
                ROUTINE_WATCH_MAX_ITEMS
                if a_request_per_hit
                else MAIL_SEARCH_PAGES_MAX * settings.api_max_items_per_request
            ),
            lia_addresses=mailbox.lia_addresses,
            headers_only=True,
            received_by=identity,
        )
    if found.stopped_short or found.next_page_token:
        logger.info(
            "awaited_mail_window_cut", user_id=str(mailbox.user_id), read=len(found.messages)
        )
    return found.messages


def _plain_word(query: str) -> str:
    """The longest word of the query a search can carry as a word; empty when it has none."""
    words = [word for word in _PLAIN_WORD.findall(query.lower()) if word not in _SEARCH_OPERATORS]
    return max(words, key=len, default="")


def _matching(
    client: EmailClientProtocol, messages: Sequence[Mapping[str, Any]], query: str
) -> dict[str, AwaitedMail]:
    """The messages the watch awaits, by what names each for good."""
    awaited: dict[str, AwaitedMail] = {}
    for message in messages:
        subject, sender = str(message.get("subject") or ""), str(message.get("from") or "")
        if is_awaited(query, subject, sender):
            identity = _identity(client, message) or f"{sender}|{subject}"
            awaited[identity] = AwaitedMail(
                identity=identity, subject=subject.strip() or _NO_SUBJECT
            )
    return awaited


def _identity(client: EmailClientProtocol, message: Mapping[str, Any]) -> str:
    """What names a message wherever it is filed: its id, or its ``Message-ID`` header.

    A mail announced in the inbox and filed since would otherwise be a new one.
    """
    own = str(message.get("id") or "")
    if client.MESSAGE_ID_SURVIVES_A_MOVE:
        return own
    return str(message.get("rfc_message_id") or "") or own


__all__ = ["AwaitedMail", "fetch_awaited_mail"]
