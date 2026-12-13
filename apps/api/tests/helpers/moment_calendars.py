"""Fake calendars for the moment detectors: what a pass reads, and what it cannot.

Shared by the detection pass, the three calendar detectors and their sweep: a
client whose owned calendars answer windows the way ``read_owned_events`` asks
them, and the openers ``open_active_calendar`` stands for.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, MagicMock

from src.domains.connectors.calendar_access import CalendarAccess, CalendarUnavailable

#: The account's main calendar, under the id Google lists it by: an ADDRESS.
MAIN_CALENDAR = "moi@example.com"

Opener = Callable[[Any], AbstractAsyncContextManager[Any]]


def owned_calendar_client(
    items: list[dict[str, Any]] | Exception,
    *,
    held: dict[str, list[dict[str, Any]] | Exception] | None = None,
) -> MagicMock:
    """A calendar client: the main calendar holds ``items`` unless ``held`` says more.

    Args:
        items: The main calendar's events, or the failure its window read raises.
        held: Every owned calendar and what it holds, in place of ``items``.

    Returns:
        A client answering ``list_calendars`` and ``list_events_window``.
    """
    calendars: dict[str, Any] = {MAIN_CALENDAR: items} if held is None else held
    client = MagicMock()
    client.list_calendars = AsyncMock(
        return_value={
            "items": [
                {"id": key, "accessRole": "owner", "primary": key == MAIN_CALENDAR}
                for key in calendars
            ]
        }
    )

    async def window(calendar_id: str, *_: Any, **__: Any) -> dict[str, Any]:
        answer = calendars.get(calendar_id, [])
        if isinstance(answer, Exception):
            raise answer
        return {"events": answer, "truncated": False}

    client.list_events_window = AsyncMock(side_effect=window)
    client.close = AsyncMock()
    return client


def calendar_opener(
    items: list[dict[str, Any]] | Exception,
    *,
    default: str = "primary",
    held: dict[str, list[dict[str, Any]] | Exception] | None = None,
    client: MagicMock | None = None,
) -> Opener:
    """What ``open_active_calendar`` yields for an account with a calendar."""
    opened = client or owned_calendar_client(items, held=held)

    @asynccontextmanager
    async def _open(_user_id: Any) -> AsyncIterator[CalendarAccess]:
        yield CalendarAccess(client=opened, calendar_id=default, connector_type=None)

    return _open


def unavailable_calendar(reason: CalendarUnavailable = CalendarUnavailable.NO_CONNECTOR) -> Opener:
    """What ``open_active_calendar`` yields when it cannot open one, and why."""

    @asynccontextmanager
    async def _open(_user_id: Any) -> AsyncIterator[CalendarUnavailable]:
        yield reason

    return _open


def event_reader(event: dict[str, Any] | Exception | None) -> Opener:
    """What a revalidation opens: a calendar whose ``get_event`` answers ``event``."""
    client = MagicMock()
    if isinstance(event, Exception):
        client.get_event = AsyncMock(side_effect=event)
    else:
        client.get_event = AsyncMock(return_value=event)
    client.list_calendars = AsyncMock(
        return_value={"items": [{"id": MAIN_CALENDAR, "accessRole": "owner", "primary": True}]}
    )
    client.close = AsyncMock()
    return calendar_opener([], client=client)
