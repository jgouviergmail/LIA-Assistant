"""A calendar write reaches an occurrence only when its provider can identify one.

CalDAV currently exposes a series UID for every expanded occurrence. Google and
Graph expose occurrence IDs, but also accept the master's ID at their write door.
Every surface reads this rule against the freshly fetched target before a write.
"""

from collections.abc import Mapping
from typing import TYPE_CHECKING, Final, Literal

from src.core.constants import CALENDAR_LIST_PAGE_MAX
from src.domains.connectors.clients.event_recurrence import RecurrenceNotHeldError, is_series
from src.domains.connectors.models import CONNECTOR_FUNCTIONAL_CATEGORIES, ConnectorType
from src.domains.connectors.preferences.resolver import is_preferred
from src.infrastructure.startup.errors import StartupCompletenessError

if TYPE_CHECKING:
    from src.domains.connectors.clients.protocols import CalendarClientProtocol


class CalendarTargetUnresolvedError(ValueError):
    """A mutable alias could not be resolved to one durable provider calendar id."""


def is_concrete_calendar_target(provider: ConnectorType, selected: object) -> bool:
    """Native Google/Graph addresses are ids; CalDAV also accepts mutable names."""
    if not isinstance(selected, str) or not selected or selected == "primary":
        return False
    return provider != ConnectorType.APPLE_CALENDAR or selected.startswith("https://")


async def canonical_calendar_target(
    client: CalendarClientProtocol, provider: ConnectorType, selected: str
) -> str:
    """Resolve mutable aliases once before a preview or an immediate provider mutation.

    Explicit concrete identifiers require no additional read. A partial listing
    may prove the provider's unique primary, but cannot prove a name unique.
    Missing, ambiguous, malformed and truncated name lookups fail closed.
    """
    if is_concrete_calendar_target(provider, selected):
        return selected
    listed = await client.list_calendars(max_results=CALENDAR_LIST_PAGE_MAX)
    entries = listed.get("items")
    if not isinstance(entries, list) or (selected != "primary" and listed.get("truncated")):
        raise CalendarTargetUnresolvedError("Select the calendar by its exact identifier.")
    candidates = [
        item.get("id")
        for item in entries
        if isinstance(item, Mapping) and _matches_calendar_alias(item, selected)
    ]
    if len(candidates) != 1 or not is_concrete_calendar_target(provider, candidates[0]):
        raise CalendarTargetUnresolvedError("Select the calendar by its exact identifier.")
    result = candidates[0]
    assert isinstance(result, str)
    return result


def _matches_calendar_alias(item: Mapping[str, object], selected: str) -> bool:
    if selected == "primary":
        return item.get("primary") is True
    return is_preferred(selected, item.get("summary"))


EventScope = Literal["occurrence", "series"]

# The workbench derives its published occurrence-edit feature from this declaration.
OCCURRENCE_IDS: Final[Mapping[ConnectorType, bool]] = {
    ConnectorType.GOOGLE_CALENDAR: True,
    ConnectorType.MICROSOFT_CALENDAR: True,
    ConnectorType.APPLE_CALENDAR: False,
}


def assert_calendar_target_completeness() -> None:
    """Refuse an undeclared calendar provider before any writes are offered."""
    if set(OCCURRENCE_IDS) != CONNECTOR_FUNCTIONAL_CATEGORIES["calendar"]:
        raise StartupCompletenessError("Calendar occurrence identity declaration is incomplete")


def require_safe_event_target(
    provider: ConnectorType, event: Mapping[str, object], scope: object
) -> None:
    """Refuse a scope the fetched event cannot represent, without widening the request.

    Args:
        provider: The resolved account calendar provider.
        event: Its current event, normalized by that provider's client.
        scope: The requested scope; absent on older drafts means one occurrence.

    Raises:
        RecurrenceNotHeldError: An unreadable scope or a series reached without consent.
        KeyError: A provider with no declared occurrence identity; never admit it by default.
    """
    native_occurrences = OCCURRENCE_IDS[provider]
    if scope not in (None, "occurrence", "series"):
        raise RecurrenceNotHeldError("scope must be 'occurrence' or 'series'.")
    if scope == "series" or not is_series(event):
        return
    if native_occurrences and event.get("recurringEventId"):
        return
    raise RecurrenceNotHeldError(
        "This calendar target cannot represent one occurrence. "
        "Do not change scope unless the person explicitly requests the whole series."
    )


assert_calendar_target_completeness()
