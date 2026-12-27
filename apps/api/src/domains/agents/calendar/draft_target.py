"""Resolve the calendar before reading the target a confirmation preview binds.

An event that exists is reached in ONE calendar (``resolve_preview_calendar``). A new one
goes in a calendar its card names and its person may change: ``new_event_destination`` reads
the account's calendars ONCE for both, so a correction asks the provider nothing (ADR-132,
amendment 2026-12-25), and refuses before the card what nobody could write in.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final
from uuid import UUID

from src.core.constants import CALENDAR_LIST_PAGE_MAX
from src.domains.agents.draft_destination import DraftDestination, designated
from src.domains.connectors.clients.calendar_lists import calendar_label, is_writable
from src.domains.connectors.clients.calendar_targets import (
    CalendarTargetUnresolvedError,
    canonical_calendar_target,
    is_concrete_calendar_target,
)
from src.domains.connectors.clients.protocols import CalendarClientProtocol
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.preferences.owner_defaults import (
    CALENDAR,
    configured_owner_container,
    resolve_owner_calendar_id,
)
from src.domains.connectors.preferences.resolver import resolve_calendar_name

#: Said to the model, never to the person: technical English, no value echoed (ADR-256).
UNKNOWN_CALENDAR: Final = (
    "No calendar answers to this id or name. Read the account's calendars with "
    "list_calendars_tool, then pass the id or the exact name of one of them."
)
AMBIGUOUS_CALENDAR: Final = (
    "Several calendars answer to this name. Pass the id of the one meant: "
    "list_calendars_tool gives each calendar's id."
)
READ_ONLY_CALENDAR: Final = (
    "The account can read this calendar but cannot write in it. Pass one it can write in: "
    "list_calendars_tool gives each calendar's access role."
)
NO_MAIN_CALENDAR: Final = (
    "The account's main calendar cannot be told. Pass the id of the calendar meant: "
    "list_calendars_tool gives each calendar's id."
)


async def resolve_event_calendar(
    client: CalendarClientProtocol, owner: UUID, provider: ConnectorType, requested: str | None
) -> str:
    """Resolve the calendar before its preview; an unknown explicit ID is never another calendar."""
    if requested is None or requested == "primary":
        return await resolve_owner_calendar_id(
            client=client, owner_id=owner, connector_type=provider
        )
    return await resolve_calendar_name(client=client, name=requested, fallback=requested)


async def resolve_preview_calendar(
    client: CalendarClientProtocol, owner: UUID, provider: ConnectorType, requested: str | None
) -> str:
    """Capture a durable calendar address, never a provider alias or unresolved CalDAV name."""
    if (
        provider == ConnectorType.APPLE_CALENDAR
        and requested is not None
        and requested != "primary"
    ):
        selected = requested
    else:
        selected = await resolve_event_calendar(client, owner, provider, requested)
    return await canonical_calendar_target(client, provider, selected)


@dataclass(frozen=True)
class EventDestination:
    """Where a new event goes, and where a correction could send it instead.

    Attributes:
        calendar_id: The calendar's durable address.
        name: What the card calls it; its address when the listing does not name it.
        choices: Every calendar of the account an event can be written in.
    """

    calendar_id: str
    name: str
    choices: tuple[DraftDestination, ...] = ()

    def draft_fields(self) -> dict[str, Any]:
        """The arguments of ``create_event_draft`` that say where the event goes."""
        return {
            "calendar_id": self.calendar_id,
            "calendar_name": self.name,
            "destinations": self.choices,
        }


async def new_event_destination(
    client: CalendarClientProtocol, owner: UUID, provider: ConnectorType, requested: str | None
) -> EventDestination:
    """Where a new event goes, from one reading of the account's calendars.

    Args:
        client: The account's calendar client.
        owner: The account.
        provider: Its calendar provider.
        requested: The calendar named, by its id or by its name; the settings' default one
            when none is, else the account's main one.

    Returns:
        The calendar, and the ones a correction may name.

    Raises:
        CalendarTargetUnresolvedError: No calendar, several, or one nobody can write in
            answers to what was asked.
    """
    named = requested if requested and requested != "primary" else None
    preferred = None if named else await configured_owner_container(owner, provider, CALENDAR)
    listed = await client.list_calendars(max_results=CALENDAR_LIST_PAGE_MAX)
    entries = _entries(listed)
    writable = [entry for entry in entries if is_writable(entry)]
    choices = tuple(_choice(entry) for entry in writable if calendar_label(entry))
    if named is None:
        return _shown(_default_entry(writable, preferred), choices)
    found = designated(writable, named, _spellings)
    if len(found) == 1:
        return _shown(found[0], choices)
    if found:
        raise CalendarTargetUnresolvedError(AMBIGUOUS_CALENDAR)
    if designated(entries, named, _spellings):
        raise CalendarTargetUnresolvedError(READ_ONLY_CALENDAR)
    if not _may_be_unlisted(provider, named, cut=bool(listed.get("truncated"))):
        raise CalendarTargetUnresolvedError(UNKNOWN_CALENDAR)
    return EventDestination(calendar_id=named, name=named, choices=choices)


def _entries(listed: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """The calendars a listing holds that can be addressed; none when it cannot be read."""
    items = listed.get("items")
    if not isinstance(items, list):
        return []
    return [
        item
        for item in items
        if isinstance(item, Mapping) and isinstance(item.get("id"), str) and item["id"]
    ]


def _spellings(entry: Mapping[str, Any]) -> Sequence[str]:
    """A calendar's id, then the names it answers to: the person's own for it, its owner's."""
    names = (entry.get("summaryOverride"), entry.get("summary"))
    return [str(entry["id"]), *(name for name in names if isinstance(name, str) and name)]


def _default_entry(writable: list[Mapping[str, Any]], preferred: str | None) -> Mapping[str, Any]:
    """The calendar of the settings when an event can be written in it, else the main one."""
    if preferred and (chosen := designated(writable, preferred, _spellings)):
        return chosen[0]
    main = [entry for entry in writable if entry.get("primary") is True]
    if len(main) != 1:
        raise CalendarTargetUnresolvedError(NO_MAIN_CALENDAR)
    return main[0]


def _may_be_unlisted(provider: ConnectorType, named: str, *, cut: bool) -> bool:
    """Whether what no listed calendar answers to may still be one of the account's.

    Google lists the calendars a person keeps in view, not every one they may write in: an
    address it does not list is theirs to give. Graph and CalDAV list them all, so an
    address they do not hold is nobody's — unless the listing was cut.
    """
    if not is_concrete_calendar_target(provider, named):
        return False
    return cut or (provider == ConnectorType.GOOGLE_CALENDAR and "@" in named)


def _choice(entry: Mapping[str, Any]) -> DraftDestination:
    return DraftDestination(
        id=str(entry["id"]), name=calendar_label(entry), main=entry.get("primary") is True
    )


def _shown(entry: Mapping[str, Any], choices: tuple[DraftDestination, ...]) -> EventDestination:
    calendar_id = str(entry["id"])
    return EventDestination(
        calendar_id=calendar_id, name=calendar_label(entry) or calendar_id, choices=choices
    )
