"""Mutable calendar aliases are resolved once, with uncertainty stated as a refusal."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.constants import CALENDAR_LIST_PAGE_MAX
from src.domains.connectors.clients.calendar_targets import (
    CalendarTargetUnresolvedError,
    canonical_calendar_target,
)
from src.domains.connectors.models import ConnectorType

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "provider,identifier",
    [
        (ConnectorType.GOOGLE_CALENDAR, "calendar@example.org"),
        (ConnectorType.MICROSOFT_CALENDAR, "AAMkOpaqueProviderId"),
        (ConnectorType.APPLE_CALENDAR, "https://calendar.example.test/a/"),
    ],
)
async def test_explicit_concrete_identifiers_add_no_listing(
    provider: ConnectorType, identifier: str
) -> None:
    client = MagicMock(list_calendars=AsyncMock(side_effect=AssertionError("No listing needed")))
    assert await canonical_calendar_target(client, provider, identifier) == identifier
    client.list_calendars.assert_not_awaited()


@pytest.mark.parametrize(
    "provider,identifier",
    [
        (ConnectorType.GOOGLE_CALENDAR, "calendar@example.org"),
        (ConnectorType.MICROSOFT_CALENDAR, "AAMkOpaqueProviderId"),
        (ConnectorType.APPLE_CALENDAR, "https://calendar.example.test/a/"),
    ],
)
@pytest.mark.parametrize("truncated", [False, True])
async def test_provider_primary_is_concrete_even_when_unrelated_calendars_are_cut(
    provider: ConnectorType, identifier: str, truncated: bool
) -> None:
    client = MagicMock(
        list_calendars=AsyncMock(
            return_value={
                "items": [{"id": identifier, "primary": True}],
                "truncated": truncated,
            }
        )
    )
    assert await canonical_calendar_target(client, provider, "primary") == identifier
    client.list_calendars.assert_awaited_once_with(max_results=CALENDAR_LIST_PAGE_MAX)


@pytest.mark.parametrize(
    "selected,listing",
    [
        ("primary", {"items": []}),
        ("primary", {"items": [{"primary": True, "id": "primary"}]}),
        ("primary", {"items": [{"primary": True, "id": True}]}),
        (
            "primary",
            {
                "items": [
                    {"primary": True, "id": "https://a/"},
                    {"primary": True, "id": "https://b/"},
                ]
            },
        ),
        ("primary", {"items": "malformed"}),
        ("missing", {"items": []}),
        (
            "Shared",
            {
                "items": [
                    {"id": "https://a/", "summary": "Shared"},
                    {"id": "https://b/", "summary": "Shared"},
                ]
            },
        ),
        ("Shared", {"items": [{"id": "https://a/", "summary": "Shared"}], "truncated": True}),
    ],
)
async def test_unknown_or_ambiguous_alias_never_falls_back(
    selected: str, listing: dict[str, object]
) -> None:
    client = MagicMock(list_calendars=AsyncMock(return_value=listing))
    with pytest.raises(CalendarTargetUnresolvedError):
        await canonical_calendar_target(client, ConnectorType.APPLE_CALENDAR, selected)


@pytest.mark.parametrize("failure", [TimeoutError, asyncio.CancelledError])
async def test_failed_or_cancelled_listing_never_returns_an_alias(
    failure: type[BaseException],
) -> None:
    client = MagicMock(list_calendars=AsyncMock(side_effect=failure))
    with pytest.raises(failure):
        await canonical_calendar_target(client, ConnectorType.APPLE_CALENDAR, "primary")
