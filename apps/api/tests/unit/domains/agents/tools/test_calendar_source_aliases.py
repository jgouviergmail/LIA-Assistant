"""A calendar alias never survives as a mutable confirmed destination."""

from copy import deepcopy
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
import vobject

from src.domains.agents.draft_source import capture_source_target
from src.domains.agents.drafts.models import Draft, DraftType
from src.domains.agents.tools.calendar_draft_execution import (
    execute_event_delete_draft,
    execute_event_update_draft,
)
from src.domains.agents.tools.calendar_tools import (
    DeleteEventDraftTool,
    SearchEventsTool,
    UpdateEventDraftTool,
)
from src.domains.agents.tools.exceptions import ToolValidationError
from src.domains.agents.tools.react_tool_wrapper import compose_tool_message
from src.domains.connectors.clients.apple_calendar_client import AppleCalendarClient
from src.domains.connectors.clients.event_recurrence import SERIES_SCHEDULE_EDITABLE
from src.domains.connectors.clients.normalizers.calendar_normalizer import normalize_vevent
from src.domains.connectors.schemas import AppleCredentials

pytestmark = pytest.mark.unit


def test_schedule_safety_fact_is_internal_to_fresh_reads_not_the_model_or_cards() -> None:
    calendar, resource = _calendar("A")
    resource.vobject_instance.vevent.add("rdate").value = [datetime(2027, 1, 5, 9, tzinfo=UTC)]
    event = normalize_vevent(resource)
    original = deepcopy(event)
    assert event[SERIES_SCHEDULE_EDITABLE] is False
    output = SearchEventsTool().format_registry_response(
        {"events": [event], "user_timezone": "UTC", "locale": "en", "calendar_id": calendar.url}
    )
    assert SERIES_SCHEDULE_EDITABLE not in compose_tool_message(output, tool_name="get_events_tool")
    assert all(
        SERIES_SCHEDULE_EDITABLE not in item.payload for item in output.registry_updates.values()
    )
    assert event[SERIES_SCHEDULE_EDITABLE] is False
    assert event == original


def _calendar(name: str) -> tuple[MagicMock, MagicMock]:
    resource = MagicMock(
        vobject_instance=vobject.readOne(
            "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:shared-uid\r\n"
            f"SUMMARY:{name}\r\nDTSTART:20270104T090000Z\r\nDTEND:20270104T100000Z\r\n"
            "END:VEVENT\r\nEND:VCALENDAR\r\n"
        ),
        url=f"https://calendar.example.test/{name}/event.ics",
        delete=AsyncMock(),
        save=AsyncMock(),
    )
    return (
        MagicMock(
            url=f"https://calendar.example.test/{name}/",
            get_display_name=AsyncMock(return_value=name),
            search=AsyncMock(return_value=[resource]),
        ),
        resource,
    )


@pytest.mark.parametrize("operation", ["update", "delete"])
@pytest.mark.parametrize("requested", ["primary", "A"])
async def test_actual_preview_and_caldav_write_keep_the_same_calendar_after_reordering(
    operation: str, requested: str
) -> None:
    first, first_event = _calendar("A")
    second, second_event = _calendar("B")
    client = AppleCalendarClient(
        uuid4(), AppleCredentials(apple_id="synthetic@example.org", app_password="unused"), None
    )
    principal = MagicMock(get_calendars=AsyncMock(return_value=[first, second]))
    client._principal = principal
    tool = UpdateEventDraftTool() if operation == "update" else DeleteEventDraftTool()
    callback = execute_event_update_draft if operation == "update" else execute_event_delete_draft
    with (
        patch.object(client, "_rate_limit", AsyncMock()),
        patch.object(
            client,
            "_get_circuit_breaker",
            return_value=MagicMock(
                check=AsyncMock(), record_success=AsyncMock(), record_failure=AsyncMock()
            ),
        ),
        patch(
            "src.domains.agents.calendar.draft_target.resolve_owner_calendar_id",
            AsyncMock(return_value="primary"),
        ),
        patch(
            "src.domains.connectors.provider_resolver.resolve_client_for_category",
            AsyncMock(return_value=(client, client.connector_type)),
        ),
    ):
        prepared = await tool.execute_api_call(
            client,
            client.user_id,
            event_id="shared-uid",
            calendar_id=requested,
            summary="Changed" if operation == "update" else None,
            timezone="UTC",
        )
        output = tool.format_registry_response(prepared)
        payload = next(iter(output.registry_updates.values())).payload
        draft = Draft(type=DraftType(payload["draft_type"]), content=payload["content"])
        restored = Draft.model_validate_json(draft.model_dump_json())
        principal.get_calendars.return_value = [second, first]
        second.get_display_name.return_value = first.url
        first.get_display_name.return_value = "Renamed"
        result = await callback(restored.content, client.user_id, None)
    assert result["success"] is True
    assert restored.content["calendar_id"] == first.url
    if operation == "update":
        first_event.save.assert_awaited_once()
    else:
        first_event.delete.assert_awaited_once()
    second_event.save.assert_not_awaited()
    second_event.delete.assert_not_awaited()


@pytest.mark.parametrize("operation", ["update", "delete"])
@pytest.mark.parametrize("alias", ["primary", "Unresolved name"])
async def test_stored_mutable_alias_requires_a_new_preview(operation: str, alias: str) -> None:
    client = AppleCalendarClient(
        uuid4(), AppleCredentials(apple_id="synthetic@example.org", app_password="unused"), None
    )
    content = {
        "event_id": "shared-uid",
        "calendar_id": alias,
        "source_target": capture_source_target(
            client, client.connector_type, item_id="shared-uid", container_id=alias
        ).model_dump(mode="json"),
    }
    callback = execute_event_update_draft if operation == "update" else execute_event_delete_draft
    with (
        patch(
            "src.domains.connectors.provider_resolver.resolve_client_for_category",
            AsyncMock(return_value=(client, client.connector_type)),
        ),
        patch.object(client, "get_event", AsyncMock()) as read,
    ):
        result = await callback(content, client.user_id, None)
    assert result["success"] is False and result["error_code"] == "STALE_STATE"
    read.assert_not_awaited()


@pytest.mark.parametrize("operation", ["update", "delete"])
async def test_rdate_added_after_preview_refuses_actual_resource_mutation(operation: str) -> None:
    calendar, resource = _calendar("A")
    client = AppleCalendarClient(
        uuid4(), AppleCredentials(apple_id="synthetic@example.org", app_password="unused"), None
    )
    client._principal = MagicMock(get_calendars=AsyncMock(return_value=[calendar]))
    tool = UpdateEventDraftTool() if operation == "update" else DeleteEventDraftTool()
    callback = execute_event_update_draft if operation == "update" else execute_event_delete_draft
    with (
        patch.object(client, "_rate_limit", AsyncMock()),
        patch.object(
            client,
            "_get_circuit_breaker",
            return_value=MagicMock(
                check=AsyncMock(), record_success=AsyncMock(), record_failure=AsyncMock()
            ),
        ),
        patch(
            "src.domains.connectors.provider_resolver.resolve_client_for_category",
            AsyncMock(return_value=(client, client.connector_type)),
        ),
    ):
        prepared = await tool.execute_api_call(
            client,
            client.user_id,
            event_id="shared-uid",
            calendar_id=calendar.url,
            timezone="UTC",
            summary="Changed",
        )
        output = tool.format_registry_response(prepared)
        content = next(iter(output.registry_updates.values())).payload["content"]
        resource.vobject_instance.vevent.add("rdate").value = [datetime(2027, 1, 5, 9, tzinfo=UTC)]
        result = await callback(content, client.user_id, None)
        with pytest.raises(ToolValidationError):
            await tool.execute_api_call(
                client,
                client.user_id,
                event_id="shared-uid",
                calendar_id=calendar.url,
                timezone="UTC",
            )
    assert result["success"] is False and result["error_code"] == "INVALID_INPUT"
    resource.save.assert_not_awaited()
    resource.delete.assert_not_awaited()


@pytest.mark.parametrize("changed_field", ["start_datetime", "end_datetime"])
@pytest.mark.parametrize("door", ["preview", "confirmation"])
async def test_fixed_occurrence_dates_cannot_be_reported_as_a_moved_series(
    changed_field: str, door: str
) -> None:
    calendar, resource = _calendar("A")
    resource.vobject_instance.vevent.add("rdate").value = [datetime(2027, 1, 5, 9, tzinfo=UTC)]
    client = AppleCalendarClient(
        uuid4(), AppleCredentials(apple_id="synthetic@example.org", app_password="unused"), None
    )
    client._principal = MagicMock(get_calendars=AsyncMock(return_value=[calendar]))
    tool = UpdateEventDraftTool()
    with (
        patch.object(client, "_rate_limit", AsyncMock()),
        patch.object(
            client,
            "_get_circuit_breaker",
            return_value=MagicMock(
                check=AsyncMock(), record_success=AsyncMock(), record_failure=AsyncMock()
            ),
        ),
        patch(
            "src.domains.connectors.provider_resolver.resolve_client_for_category",
            AsyncMock(return_value=(client, client.connector_type)),
        ),
    ):
        if door == "preview":
            with pytest.raises(ToolValidationError):
                await tool.execute_api_call(
                    client,
                    client.user_id,
                    event_id="shared-uid",
                    calendar_id=calendar.url,
                    timezone="UTC",
                    scope="series",
                    **{changed_field: "2027-01-04T11:00:00Z"},
                )
        else:
            prepared = await tool.execute_api_call(
                client,
                client.user_id,
                event_id="shared-uid",
                calendar_id=calendar.url,
                timezone="UTC",
                scope="series",
                summary="Changed",
            )
            output = tool.format_registry_response(prepared)
            content = next(iter(output.registry_updates.values())).payload["content"]
            content.update({changed_field: "2027-01-04T11:00:00Z", "moves_series": True})
            result = await execute_event_update_draft(content, client.user_id, None)
            assert result["success"] is False and result["error_code"] == "INVALID_INPUT"
    resource.save.assert_not_awaited()
    resource.delete.assert_not_awaited()


async def test_fixed_occurrence_series_can_still_be_renamed_without_moving_its_dates() -> None:
    calendar, resource = _calendar("A")
    dates = [datetime(2027, 1, 5, 9, tzinfo=UTC)]
    resource.vobject_instance.vevent.add("rdate").value = dates
    client = AppleCalendarClient(
        uuid4(), AppleCredentials(apple_id="synthetic@example.org", app_password="unused"), None
    )
    client._principal = MagicMock(get_calendars=AsyncMock(return_value=[calendar]))
    tool = UpdateEventDraftTool()
    with (
        patch.object(client, "_rate_limit", AsyncMock()),
        patch.object(
            client,
            "_get_circuit_breaker",
            return_value=MagicMock(
                check=AsyncMock(), record_success=AsyncMock(), record_failure=AsyncMock()
            ),
        ),
        patch(
            "src.domains.connectors.provider_resolver.resolve_client_for_category",
            AsyncMock(return_value=(client, client.connector_type)),
        ),
    ):
        prepared = await tool.execute_api_call(
            client,
            client.user_id,
            event_id="shared-uid",
            calendar_id=calendar.url,
            timezone="UTC",
            scope="series",
            summary="Changed",
        )
        output = tool.format_registry_response(prepared)
        content = next(iter(output.registry_updates.values())).payload["content"]
        result = await execute_event_update_draft(content, client.user_id, None)
    assert result["success"] is True
    resource.save.assert_awaited_once()
    assert resource.vobject_instance.vevent.summary.value == "Changed"
    assert resource.vobject_instance.vevent.rdate.value == dates
    assert resource.vobject_instance.vevent.dtstart.value == datetime(2027, 1, 4, 9, tzinfo=UTC)
