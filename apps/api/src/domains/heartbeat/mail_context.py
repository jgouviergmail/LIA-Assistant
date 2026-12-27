"""The inbox's unread mail for the heartbeat decision: what is still theirs to deal with.

Two roads bring mail to a decision — a search of today's unread mail, and the EXACT new
messages a Gmail delta or a push wake names (ADR-261). New is not unread: only mail the
mailbox still marks unread is listed, read FRESH on the delta roads — a copy cached when
the mail arrived still says « unread » of a message the person opened since.

Unread is not waiting either: a message the person, or a rule of theirs, archived, filed,
trashed or reported as spam was dealt with, unopened (owner's rule, 2026-12-27). The search
names the inbox, for the three providers: Outlook says of no message whether it is there.
Gmail says it of each message a delta or a wake names, and one that left takes no place.

Unread is not unanswered either (ADR-379): a message answered from a phone's notification
may stay marked unread. Each candidate is situated in its conversation through the one
door (``connectors/mail_reply_states``, fail-open): one the person already ANSWERED is
left out — there is nothing to tell them — and an answer written but never sent is said.
The cap bounds what is announced, never what is looked at. A mail the person wrote
themself (a note to self) says so (ADR-412).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from src.core.constants import PUSH_WAKE_MAIL_MAX_MESSAGES
from src.core.mail_authorship import MAIL_AUTHORSHIP_KEY
from src.core.mail_reply_state import REPLY_STATE_KEY, ReplyState
from src.core.mail_vocabulary import is_in_inbox, is_unread
from src.domains.connectors.mail_authorship import attach_mail_authorship
from src.domains.connectors.mail_reply_states import reply_states_of
from src.domains.connectors.readable_mail import latest_readable_mail, search_readable_mail
from src.domains.heartbeat.context_sources import resolve_user_tz
from src.domains.heartbeat.wake_context import read_named_mail, wake_or_delta_messages
from src.domains.push_channels.wake import WakePayload
from src.domains.shared.lia_own_mail import lia_addresses_of
from src.infrastructure.owner_identity_reader import load_owner_identity


def format_email_date(internal_date: str | int | None, user_tz: ZoneInfo) -> str:
    """Convert email internalDate (epoch ms) to a user-local time string.

    Args:
        internal_date: Epoch milliseconds as string or int, or None.
        user_tz: User's timezone for display.

    Returns:
        Formatted string like '2026-03-15 15:30' or '?' if unavailable.
    """
    if internal_date is None:
        return "?"
    try:
        epoch_ms = int(internal_date)
        dt = datetime.fromtimestamp(epoch_ms / 1000, tz=user_tz)
        now_local = datetime.now(user_tz)
        if dt.date() == now_local.date():
            return dt.strftime("%H:%M")
        return dt.strftime("%Y-%m-%d %H:%M")
    except ValueError, TypeError, OSError, OverflowError:
        return "?"


async def _latest_mail(
    client: Any,
    user_id: UUID,
    wake: WakePayload | None,
    *,
    count: int,
    today: str,
    lia_addresses: frozenset[str],
) -> list[dict[str, Any]]:
    """The latest ``count`` messages of the inbox a decision looks at, the newest first.

    LIA's own traffic is read past, never announced: its SMS command e-mails (spec
    2026-11-18: their subject is the sending code, and the decision is a model) and what it
    exchanged with the person from its own mailbox (spec 2026-12-23: it would notify its own
    notification).

    Args:
        client: The open mailbox client.
        user_id: The account.
        wake: The push wake that woke this tick, when one did (ADR-261).
        count: How many messages the decision looks at.
        today: The person's own date, as a mailbox query writes it.
        lia_addresses: The addresses of the account's mailbox for LIA; empty for none.

    Returns:
        The messages, with their headers.
    """
    # The delta fast-path names the EXACT new inbox mail since the last tick, and a push
    # wake carries the delta its sweep already read; None => the search road (first run,
    # other provider, expired anchor, Redis down) — always fail-open.
    named = await wake_or_delta_messages(wake, client, user_id)
    if named is None:
        # Every provider accepts the Gmail-style query (normalised internally). It names
        # the inbox: Gmail reads every place but the trash and the spam otherwise.
        found = await search_readable_mail(
            client, f"is:unread in:inbox after:{today}", count=count, lia_addresses=lia_addresses
        )
        return found.messages

    async def read(message: dict[str, Any]) -> dict[str, Any] | None:
        """A wake's message is whole; a delta names an id, read FRESH."""
        if not set(message) <= {"id", "threadId"}:
            return message
        return await read_named_mail(client, message["id"])

    # Gmail alone names messages, and says of each whether it is still in the inbox.
    latest = await latest_readable_mail(
        named, read, count=count, lia_addresses=lia_addresses, takes_a_place=is_in_inbox
    )
    return [message for message in latest if is_in_inbox(message)]


def _summary(
    message: Mapping[str, Any], state: ReplyState | None, user_tz: ZoneInfo
) -> dict[str, str]:
    """One mail as the decision prompt lists it."""
    summary = {
        "from": message.get("from", ""),
        "subject": message.get("subject", ""),
        "date": format_email_date(message.get("internalDate"), user_tz),
        "snippet": message.get("snippet", ""),
    }
    # A mail the person wrote themself is told as theirs (ADR-412); the words are the
    # annotation's own, rendered by the section.
    if authorship := message.get(MAIL_AUTHORSHIP_KEY):
        summary[MAIL_AUTHORSHIP_KEY] = str(authorship)
    # The one standing worth a word here: answered mail is left out, and every other
    # listed mail is unanswered or not known.
    if state is not None and state.status == "answer_drafted":
        summary[REPLY_STATE_KEY] = state.status
    return summary


async def unread_mail_summaries(
    client: Any, user_id: UUID, user: Any, settings: Any, wake: WakePayload | None
) -> list[dict[str, str]] | None:
    """The unread mail of an open client's inbox still awaiting the person, prompt-sized.

    Args:
        client: The open mailbox client.
        user_id: The account.
        user: The account's row (its timezone).
        settings: The application settings (``heartbeat_context_emails_max``).
        wake: The push wake that woke this tick, when one did (ADR-261).

    Returns:
        One summary per mail, the newest first as the mailbox lists them; None when
        there is nothing to announce.
    """
    max_emails = settings.heartbeat_context_emails_max
    # What a decision LOOKS AT is bounded apart from what it lists: opened or answered
    # mail must not take the place of mail still waiting behind it.
    scan_max = max(max_emails, PUSH_WAKE_MAIL_MAX_MESSAGES)
    user_tz = resolve_user_tz(user)
    # Which mailbox is LIA's own: asked once, for the reading and for where each mail stands.
    lia_addresses = await lia_addresses_of(user_id)
    latest = await _latest_mail(
        client,
        user_id,
        wake,
        count=scan_max,
        today=datetime.now(user_tz).strftime("%Y/%m/%d"),
        lia_addresses=lia_addresses,
    )
    # NEW is not UNREAD: a delta lists every message that reached the inbox, and a cached
    # page may hold one opened since.
    unread = [message for message in latest if is_unread(message)]
    if not unread:
        return None
    attach_mail_authorship(unread, await load_owner_identity(user_id))
    states = await reply_states_of(
        client, unread, lia_addresses=lia_addresses, user_timezone=user_tz.key
    )
    waiting = [
        message
        for message in unread
        if (state := states.get(str(message.get("id")))) is None or state.status != "answered"
    ][:max_emails]
    if not waiting:
        return None
    return [_summary(message, states.get(str(message.get("id"))), user_tz) for message in waiting]


__all__ = ["format_email_date", "unread_mail_summaries"]
