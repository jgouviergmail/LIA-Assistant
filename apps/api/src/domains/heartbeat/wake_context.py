"""What a push wake brings to the heartbeat decision (ADR-261).

The sweep already did the expensive part before deciding to wake: it read
the Gmail delta (WITHOUT advancing the heartbeat's consumption anchor — a
refused wake must not swallow mail the next tick would have seen) and the
calendar changes, and fetched the metadata the pre-filter needed. The
payload carries those results into the aggregator so the same data is
never fetched twice:

- Gmail: the aggregator uses the payload's messages instead of the delta
  fast-path, then ADVANCES the anchor to the history id the sweep read — the
  wake consumed that mail on the tick's behalf. The mail watches read the same
  messages (ADR-281), so those put away since they arrived are among them: the
  verdict and the announcement leave them out, never this reading;
- Calendar: the changed events are appended to the upcoming ones and the
  context is stamped ``wake_trigger``, which the prompt renders as a FRESH
  section so the decision knows why it was woken.

Pure helpers + one Redis write; every failure path is fail-open.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from functools import partial
from http import HTTPStatus
from typing import Any
from uuid import UUID

import structlog

from src.core.constants import (
    GMAIL_FORMAT_METADATA,
    GMAIL_HISTORY_PAGES_MAX,
    PUSH_WAKE_MAIL_MAX_MESSAGES,
)
from src.core.exceptions import ConnectorAPIError
from src.core.mail_vocabulary import is_in_inbox
from src.core.prompt_store import read_prompt_file
from src.domains.connectors.clients.gmail_history import read_history
from src.domains.connectors.readable_mail import MessageGone, latest_readable_mail
from src.domains.push_channels.wake import WakePayload
from src.domains.push_channels.wake_filter import (
    CalendarWakeRules,
    MailWakeRules,
    WakeVerdict,
    any_calendar_passes,
    any_mail_passes,
)

logger = structlog.get_logger(__name__)


async def gmail_delta_preview(client: Any, anchor: str) -> tuple[list[str], str | None]:
    """The messages received since ``anchor``, WITHOUT touching any anchor.

    Those the person or a rule put away are named too: a mail watch awaits them.

    Args:
        client: A Gmail client exposing ``get_history``.
        anchor: The heartbeat's consumption anchor (history id).

    Returns:
        ``(message_ids, new_history_id)`` — ids deduplicated in order; the
        new history id to store IF the wake is served. Raises nothing: an
        expired anchor (404) or any failure yields ``([], None)``.
    """
    try:
        # Every page, the anchor never past what was read (gmail_history).
        read = await read_history(client, anchor, pages_max=GMAIL_HISTORY_PAGES_MAX)
    except Exception as exc:  # noqa: BLE001 — fail-open, the tick keeps its own path
        logger.debug("push_wake_gmail_preview_failed", error=str(exc))
        return [], None
    return read.received_message_ids(), read.resume_from


async def read_named_mail(client: Any, message_id: str) -> dict[str, Any] | None:
    """The metadata of one message a Gmail history named, read FRESH.

    A decision asks whether the message is still unread, and a copy cached when it
    arrived would answer for one opened since. The history is older than this read: a
    message deleted in between is an answer, not a failure.

    Args:
        client: The open Gmail client.
        message_id: The id the history named.

    Returns:
        The message, or None when it could not be read (best-effort: one unreadable
        message fails neither a wake nor a tick).

    Raises:
        MessageGone: The message was deleted for good.
    """
    try:
        message: dict[str, Any] | None = await client.get_message(
            message_id, format=GMAIL_FORMAT_METADATA, use_cache=False, may_be_gone=True
        )
    except Exception as exc:  # noqa: BLE001 — one unreadable message is not a failure
        if isinstance(exc, ConnectorAPIError) and exc.status_code == HTTPStatus.NOT_FOUND:
            raise MessageGone from exc
        logger.debug("heartbeat_named_mail_unread", error_type=type(exc).__name__)
        return None
    return message


async def fetch_mail_metadata(
    client: Any, message_ids: list[str], lia_addresses: frozenset[str]
) -> list[dict[str, Any]]:
    """Metadata of the latest ``PUSH_WAKE_MAIL_MAX_MESSAGES`` of the inbox (best-effort).

    The LATEST arrivals: a delta lists the oldest first, and a wake is about the news.
    A message that left the inbox is read and handed too, for the mail watches, and takes the
    place of none still there: one provider call each, ``MAIL_PASSED_OVER_MAX`` more at most.
    LIA's own traffic is read past, so a push made only of it wakes nothing and takes the
    place of nobody's mail: its SMS command e-mails (spec 2026-11-18: no mail watch or
    decision reads their code) and what it sent from its own mailbox (spec 2026-12-23: its
    notification arrives in the very inbox this push watches).

    Args:
        client: The open Gmail client.
        message_ids: The delta's ids, oldest first.
        lia_addresses: The addresses of the account's mailbox for LIA
            (``lia_own_mail.lia_addresses_of``); empty when it has none.

    Returns:
        The metadata read, the latest first, LIA's own traffic apart.
    """

    return await latest_readable_mail(
        message_ids[::-1],
        partial(read_named_mail, client),
        count=PUSH_WAKE_MAIL_MAX_MESSAGES,
        lia_addresses=lia_addresses,
        takes_a_place=is_in_inbox,
    )


def mail_verdict(messages: list[dict[str, Any]], rules: MailWakeRules) -> WakeVerdict:
    """The pre-filter over the fetched metadata."""
    return any_mail_passes(messages, rules)


async def fetch_calendar_changes(
    client: Any,
    *,
    calendar_id: str,
    since: datetime,
    lookahead_hours: int,
) -> list[dict[str, Any]]:
    """Events updated since ``since`` that start within the lookahead (best-effort)."""
    now = datetime.now(UTC)
    try:
        result = await client.list_updated_events(
            calendar_id=calendar_id,
            updated_min=since.isoformat(),
            time_min=now.isoformat(),
            time_max=(now + timedelta(hours=lookahead_hours)).isoformat(),
            max_results=20,
            fields=[
                "id",
                "summary",
                "start",
                "end",
                "location",
                "updated",
                "status",
                "organizer",
                "attendees",
            ],
        )
    except Exception as exc:  # noqa: BLE001 — fail-open
        logger.debug("push_wake_calendar_fetch_failed", error=str(exc))
        return []
    return list(result.get("items", []))


def calendar_verdict(
    events: list[dict[str, Any]], *, user_email: str, rules: CalendarWakeRules
) -> WakeVerdict:
    """The pre-filter over the fetched calendar changes."""
    return any_calendar_passes(events, user_email=user_email, now=datetime.now(UTC), rules=rules)


async def advance_gmail_anchor(user_id: UUID, new_history_id: str | None) -> None:
    """Store the anchor the served wake consumed (the tick must not re-read it)."""
    if not new_history_id:
        return
    try:
        from src.domains.heartbeat.gmail_delta import _store_anchor
        from src.infrastructure.cache.redis import get_redis_cache

        await _store_anchor(await get_redis_cache(), user_id, new_history_id)
    except Exception as exc:  # noqa: BLE001 — fail-open: at worst one mail is seen twice
        logger.debug("push_wake_anchor_store_failed", error=str(exc))


#: What each provider's wake is, in the decision prompt's own words. The
#: SENTENCE lives in the versioned prompt file; this table only says which
#: event happened — a prompt fragment never lives in a ``.py`` (CLAUDE.md).
_WAKE_TRIGGERS: dict[str, str] = {
    "google_gmail": "new mail arrived minutes ago",
    "google_calendar": "the calendar just changed",
}


def fresh_section(provider: str | None) -> str | None:
    """The FRESH line the decision context opens with when woken by a push.

    Args:
        provider: The push provider that woke the decision, or None on a tick.

    Returns:
        The rendered line, or None when the trigger has no wording (a tick,
        a Drive wake — which never produces a decision).
    """
    trigger = _WAKE_TRIGGERS.get(provider or "")
    if trigger is None:
        return None
    return build_fresh_block(trigger)


def build_fresh_block(trigger: str) -> str:
    """Render the FRESH line from its versioned prompt, and nothing else.

    No inline fallback: the one that existed had already lost the file's rule
    (« an interruption still has to earn itself ») — a fallback that contradicts
    the versioned text is the 2026-09-06 trap, and a missing file is a broken
    deployment that must fail loudly (prompt audit 2026-09-12).

    Args:
        trigger: The wording of the event that woke the decision.

    Returns:
        The rendered FRESH line.
    """
    return read_prompt_file("heartbeat_wake_fresh_prompt").strip().format(trigger=trigger)


async def wake_or_delta_messages(
    wake: WakePayload | None, client: Any, user_id: UUID
) -> list[dict[str, Any]] | None:
    """The aggregator's mail source, the latest first: the wake's messages when woken by
    Gmail (advancing the anchor on the tick's behalf), else the delta fast-path."""
    if wake is not None and wake.provider == "google_gmail" and wake.messages:
        await advance_gmail_anchor(user_id, wake.new_history_id)
        return [dict(m) for m in wake.messages]
    from src.domains.heartbeat.gmail_delta import delta_messages_or_none

    delta = await delta_messages_or_none(client, user_id)
    return [dict(m) for m in delta] if delta is not None else None


def merge_wake_events(
    wake: WakePayload | None, events: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Upcoming events plus the changed ones the sweep fetched (deduplicated by id)."""
    if wake is None or wake.provider != "google_calendar" or not wake.events:
        return events
    known = {e.get("id") for e in events}
    return events + [dict(e) for e in wake.events if e.get("id") not in known]
