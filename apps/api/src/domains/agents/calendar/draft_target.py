"""Resolve the calendar before reading the target a confirmation preview binds."""

from uuid import UUID

from src.domains.connectors.clients.calendar_targets import canonical_calendar_target
from src.domains.connectors.clients.protocols import CalendarClientProtocol
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.preferences.owner_defaults import resolve_owner_calendar_id
from src.domains.connectors.preferences.resolver import resolve_calendar_name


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
