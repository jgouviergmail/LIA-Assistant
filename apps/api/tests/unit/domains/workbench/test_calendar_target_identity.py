"""A Workbench read and subsequent write keep the same concrete calendar."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest

from src.core.exceptions import BaseAPIException
from src.domains.connectors.active_client import ActiveClient
from src.domains.connectors.clients.apple_calendar_client import AppleCalendarClient
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import AppleCredentials
from src.domains.workbench import calendar_service
from src.domains.workbench.features import WorkbenchTool
from src.domains.workbench.schemas.calendar import EventChange

pytestmark = pytest.mark.unit


def _install_door(client: object, owner: UUID, monkeypatch: pytest.MonkeyPatch) -> None:
    @asynccontextmanager
    async def opened(tool: WorkbenchTool, user_id: UUID) -> AsyncIterator[ActiveClient]:
        assert tool == WorkbenchTool.CALENDAR and user_id == owner
        yield ActiveClient(
            client=client, connector_type=ConnectorType.APPLE_CALENDAR, preferred_name=None
        )

    monkeypatch.setattr(calendar_service, "open_tool_client", opened)


@pytest.mark.parametrize("operation", ["update", "delete"])
async def test_changed_primary_order_cannot_redirect_the_write(
    operation: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = uuid4()
    client = AppleCalendarClient(
        owner, AppleCredentials(apple_id="synthetic@example.invalid", app_password="unused"), None
    )
    first = MagicMock(
        url="https://calendar.invalid/a/", get_display_name=AsyncMock(return_value="First")
    )
    second = MagicMock(
        url="https://calendar.invalid/b/", get_display_name=AsyncMock(return_value="Second")
    )
    principal = MagicMock(get_calendars=AsyncMock(return_value=[first, second]))
    monkeypatch.setattr(client, "_principal", principal)
    resources = {
        item.url: MagicMock(delete=AsyncMock(), save=AsyncMock()) for item in (first, second)
    }
    catalogue = AsyncMock(
        return_value={
            "items": [
                {"id": first.url, "summary": "First", "primary": True},
                {"id": second.url, "summary": "Second", "primary": False},
            ]
        }
    )
    monkeypatch.setattr(client, "list_calendars", catalogue)
    observed: list[str] = []

    async def read(event_id: str, calendar_id: str) -> dict[str, object]:
        selected = await client._get_calendar(calendar_id)
        observed.append(str(selected.url))
        principal.get_calendars.return_value = [second, first]
        return {
            "id": event_id,
            "summary": "One occurrence",
            "start": {"dateTime": "2026-11-29T10:00:00Z"},
            "end": {"dateTime": "2026-11-29T11:00:00Z"},
        }

    async def find(calendar: MagicMock, event_id: str) -> MagicMock:
        assert event_id == "copied-uid"
        return resources[str(calendar.url)]

    async def delete(event_id: str, calendar_id: str, *, send_updates: str) -> dict[str, object]:
        result = await client._delete_event_impl(event_id, calendar_id, send_updates)
        return dict(result)

    async def update(event_id: str, *, calendar_id: str, **kwargs: object) -> dict[str, object]:
        selected = await client._get_calendar(calendar_id)
        await resources[str(selected.url)].save()
        return await read(event_id, calendar_id)

    monkeypatch.setattr(client, "get_event", read)
    monkeypatch.setattr(client, "_find_event_by_uid", find)
    monkeypatch.setattr(client, "delete_event", delete)
    monkeypatch.setattr(client, "update_event", update)
    _install_door(client, owner, monkeypatch)
    if operation == "delete":
        await calendar_service.delete_event(
            owner, calendar_id="primary", event_id="copied-uid", notify=None
        )
        resources[first.url].delete.assert_awaited_once()
        resources[second.url].delete.assert_not_awaited()
    else:
        result = await calendar_service.update_event(
            owner, EventChange(calendar_id="primary", event_id="copied-uid", summary="Changed")
        )
        resources[first.url].save.assert_awaited_once()
        resources[second.url].save.assert_not_awaited()
        assert result.calendar_id == first.url
    assert set(observed) == {first.url}
    catalogue.assert_awaited_once()


@pytest.mark.parametrize("operation", ["update", "delete"])
@pytest.mark.parametrize("case", ["absent", "ambiguous", "truncated", "unavailable"])
async def test_unresolved_calendar_refuses_before_reading_or_writing_an_event(
    operation: str, case: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = uuid4()
    items = [{"id": "https://calendar.invalid/a/", "summary": "Shared"}]
    if case == "absent":
        items = []
    elif case == "ambiguous":
        items.append({"id": "https://calendar.invalid/b/", "summary": "Shared"})
    client = MagicMock(
        list_calendars=AsyncMock(return_value={"items": items, "truncated": case == "truncated"}),
        get_event=AsyncMock(),
        update_event=AsyncMock(),
        delete_event=AsyncMock(),
    )
    if case == "unavailable":
        client.list_calendars.side_effect = TimeoutError
    _install_door(client, owner, monkeypatch)
    with pytest.raises(BaseAPIException) as caught:
        if operation == "update":
            await calendar_service.update_event(
                owner, EventChange(calendar_id="Shared", event_id="copied-uid", summary="Changed")
            )
        else:
            await calendar_service.delete_event(
                owner, calendar_id="Shared", event_id="copied-uid", notify=None
            )
    assert isinstance(caught.value.detail, dict)
    assert caught.value.detail["code"] == (
        "provider_unavailable" if case == "unavailable" else "invalid_request"
    )
    client.get_event.assert_not_awaited()
    client.update_event.assert_not_awaited()
    client.delete_event.assert_not_awaited()


@pytest.mark.parametrize(
    "extra", ["RDATE:20261201T100000Z", "EXDATE:20261201T100000Z", "EXRULE:FREQ=WEEKLY"]
)
@pytest.mark.parametrize("reschedule", [True, False])
async def test_complex_series_can_be_renamed_but_not_silently_partially_rescheduled(
    extra: str, reschedule: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = uuid4()
    raw = {
        "id": "series",
        "summary": "Series",
        "start": {"dateTime": "2026-11-29T10:00:00Z"},
        "end": {"dateTime": "2026-11-29T11:00:00Z"},
        "recurrence": ["RRULE:FREQ=DAILY", extra],
    }
    client = MagicMock(
        get_event=AsyncMock(return_value=raw),
        update_event=AsyncMock(return_value={**raw, "summary": "Changed"}),
    )
    _install_door(client, owner, monkeypatch)
    request = EventChange(
        calendar_id="https://calendar.invalid/a/",
        event_id="series",
        scope="series",
        summary="Changed",
        start="2026-11-29T12:00:00" if reschedule else None,
        end="2026-11-29T13:00:00" if reschedule else None,
        all_day=False if reschedule else None,
        timezone="UTC",
    )
    if reschedule:
        with pytest.raises(BaseAPIException) as caught:
            await calendar_service.update_event(owner, request)
        assert isinstance(caught.value.detail, dict)
        assert caught.value.detail["code"] == "not_supported_by_provider"
        client.update_event.assert_not_awaited()
    else:
        result = await calendar_service.update_event(owner, request)
        assert result.summary == "Changed"
        client.update_event.assert_awaited_once()
