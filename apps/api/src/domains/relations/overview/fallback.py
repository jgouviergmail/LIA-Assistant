"""The by-name last resort, for a person with no address on their card.

The address path is the exact one and it is tried first. But a person the
address book holds no mailbox for would otherwise come back with nothing at
all — so the old by-name search runs, and its results are FLAGGED
(``*_matched_by_name``). That flag is the whole point: matching a person's name
against MIME headers and event text finds strangers and misses real threads, so
the assistant must be able to say "found by name, possibly incomplete or
off-target" instead of presenting it as fact.

The provider client comes from ``providers.client.open_category_client`` — the
module that already owns "resolve the active connector, instantiate it, close
its transport on every path" — and the calendar from the shared calendar door
(``open_active_calendar``), which also names the default calendar: every
calendar the account owns is searched, as for the card (``calendar_lists``).
This file used to carry its own copy of that resolution, which closed the
client in a ``finally`` of its own and left it open whenever resolution itself
failed halfway.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import structlog

from src.core.constants import CALENDARS_READ_MAX
from src.core.mail_authorship import MAIL_AUTHORSHIP_KEY, mail_authorship_fields
from src.core.mail_reply_state import REPLY_STATE_KEY, reply_state_fields
from src.domains.connectors.calendar_access import CalendarAccess, open_active_calendar
from src.domains.connectors.clients.calendar_lists import calendars_to_read
from src.domains.connectors.clients.event_order import soonest_first
from src.domains.connectors.mail_authorship import attach_mail_authorship
from src.domains.connectors.mail_reply_states import attach_reply_states
from src.domains.connectors.readable_mail import search_readable_mail
from src.domains.relations.overview_scope import OverviewSection, RelationOverviewScope
from src.domains.relations.providers.client import ProviderNotConfigured, open_category_client
from src.domains.relations.providers.schemas import ContextStatus, RelationContext
from src.domains.shared.lia_own_mail import lia_addresses_of
from src.infrastructure.owner_identity_reader import load_owner_identity

if TYPE_CHECKING:
    from uuid import UUID

logger = structlog.get_logger(__name__)

_RECENT_EMAILS_LIMIT = 5
_UPCOMING_EVENTS_DAYS = 30
_UPCOMING_EVENTS_LIMIT = 5


async def fetch_recent_emails(user_id: UUID, person_name: str) -> list[dict[str, str]] | None:
    """Last exchanges with the person, searched by NAME on the active provider.

    Args:
        user_id: Owner of the mailbox.
        person_name: The name to search for.

    Returns:
        The messages found, or None when no email connector is usable.
    """
    try:
        async with open_category_client("email", user_id) as opened:
            client = opened.client
            lia_addresses = await lia_addresses_of(user_id)
            # LIA's own traffic is never an exchange with anyone, and a model reads this:
            # its SMS command e-mails (spec 2026-11-18: their subject is the sending code)
            # and what it exchanged with the person from its own mailbox (spec 2026-12-23).
            found = await search_readable_mail(
                client,
                person_name,
                count=_RECENT_EMAILS_LIMIT,
                lia_addresses=lia_addresses,
            )
            messages = found.messages
            # A mail found by name says where it stands too (ADR-379): one already
            # answered is never told as awaiting an answer. Instants in UTC.
            await attach_reply_states(
                client, messages, lia_addresses=lia_addresses, user_timezone="UTC"
            )
            # A search by name finds both sides: what the owner wrote says so (ADR-412).
            attach_mail_authorship(messages, await load_owner_identity(user_id))
    except ProviderNotConfigured:
        return None
    return [
        {
            "subject": message.get("subject", ""),
            "from": message.get("from", ""),
            **mail_authorship_fields(message.get(MAIL_AUTHORSHIP_KEY)),
            "date": str(message.get("internalDate", "")),
            "snippet": (message.get("snippet") or "")[:160],
            **reply_state_fields(message.get(REPLY_STATE_KEY)),
        }
        for message in messages
    ]


async def fetch_upcoming_events(user_id: UUID, person_name: str) -> list[dict[str, Any]] | None:
    """Upcoming events mentioning the person (next 30 days), in every calendar the account owns.

    The provider's own word search, asked of each calendar (``calendar_lists``:
    the default says where an event is created, never where a meeting is); the
    soonest are kept across calendars, each meeting once.

    Args:
        user_id: Owner of the calendars.
        person_name: The name to search for.

    Returns:
        The events found, or None when no calendar connector is usable.
    """
    now = datetime.now(UTC)
    time_min, time_max = now.isoformat(), (now + timedelta(days=_UPCOMING_EVENTS_DAYS)).isoformat()
    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    # The shared calendar door: no session held while the provider answers (ADR-304).
    async with open_active_calendar(user_id) as access:
        if not isinstance(access, CalendarAccess):
            return None
        calendars = await calendars_to_read(
            access.client, access.calendar_id, bound=CALENDARS_READ_MAX
        )
        for calendar_id in calendars.ids:
            page = await access.client.list_events(
                time_min=time_min,
                time_max=time_max,
                max_results=_UPCOMING_EVENTS_LIMIT,
                calendar_id=calendar_id,
                query=person_name,
                fields=["id", "summary", "start", "end", "location", "attendees"],
            )
            for event in page.get("items") or []:
                key = str(event.get("id") or "")
                if key in seen:
                    continue
                if key:
                    seen.add(key)
                found.append(event)
    return [
        {
            "title": event.get("summary", "Untitled"),
            "start": (event.get("start") or {}).get("dateTime")
            or (event.get("start") or {}).get("date"),
            "location": event.get("location"),
        }
        for event in soonest_first(found)[:_UPCOMING_EVENTS_LIMIT]
    ]


async def fill_by_name(
    blocks: dict[str, Any],
    unavailable: list[str],
    user_id: UUID,
    person_name: str,
    scope: RelationOverviewScope,
    context: RelationContext,
) -> list[str]:
    """Fill the sections an absent address left empty, and flag what it found.

    Only ``no_address`` triggers it. A provider that is absent or broken is a
    different answer, and retrying it by name would answer a question nobody
    could ask — and would present a provider outage as data.

    Args:
        blocks: Payload being assembled, mutated in place.
        unavailable: Sections that could not be read.
        user_id: Owner.
        person_name: The name to fall back on.
        scope: What the reader ticked.
        context: The provider half, for the per-section statuses.

    Returns:
        The remaining unavailable sections (those the fallback did not fill).
    """
    remaining = list(unavailable)
    fallbacks = (
        (OverviewSection.EMAILS, "emails", fetch_recent_emails, context.emails),
        (OverviewSection.EVENTS, "events", fetch_upcoming_events, context.events),
    )
    for section, key, fetcher, payload in fallbacks:
        if section.value not in remaining or not scope.includes(section):
            continue
        if payload.status is not ContextStatus.NO_ADDRESS:
            continue
        try:
            found = await fetcher(user_id, person_name)
        except Exception as exc:  # noqa: BLE001 — a last resort never raises
            logger.info(
                "person_overview_name_fallback_failed",
                block=key,
                error_type=type(exc).__name__,
            )
            continue
        if not found:
            continue
        blocks[key] = found[: scope.max_items]
        blocks[f"{key}_matched_by_name"] = True
        remaining.remove(section.value)
        logger.info("person_overview_name_fallback_used", user_id=str(user_id), block=key)
    return remaining
