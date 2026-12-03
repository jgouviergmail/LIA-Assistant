"""Confirmed calendar scope reaches the native provider address and its actual failure reader."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import httpx
import pytest
import vobject

from src.core.exceptions import ConnectorAPIError
from src.core.i18n_draft_refusals import get_draft_refusal_message
from src.domains.agents.draft_source import capture_source_target
from src.domains.agents.effects import runtime as effect_runtime
from src.domains.agents.effects.runtime import ClaimTicket
from src.domains.agents.services import (
    draft_executor,
    draft_executor_registry,
    draft_executor_types,
)
from src.domains.agents.tools.calendar_draft_execution import (
    execute_event_delete_draft,
    execute_event_update_draft,
)
from src.domains.connectors.clients.apple_calendar_client import AppleCalendarClient
from src.domains.connectors.clients.google_calendar_client import GoogleCalendarClient
from src.domains.connectors.clients.microsoft_calendar_client import MicrosoftCalendarClient
from src.domains.connectors.clients.normalizers.calendar_normalizer import normalize_vevent
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import AppleCredentials, ConnectorCredentials
from tests.helpers.runtime_context import installed_runtime_context

pytestmark = pytest.mark.unit


def _client(provider: ConnectorType) -> GoogleCalendarClient | MicrosoftCalendarClient:
    credentials = ConnectorCredentials(
        access_token="synthetic",
        refresh_token="unused",
        account_binding="synthetic",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    cls = (
        GoogleCalendarClient
        if provider == ConnectorType.GOOGLE_CALENDAR
        else MicrosoftCalendarClient
    )
    return cls(uuid4(), credentials, MagicMock())


def _content(
    client: GoogleCalendarClient | MicrosoftCalendarClient, scope: str | None
) -> dict[str, object]:
    return {
        "event_id": "occurrence",
        "calendar_id": "calendar@example.org",
        "scope": scope,
        "source_target": capture_source_target(
            client, client.connector_type, item_id="occurrence", container_id="calendar@example.org"
        ).model_dump(mode="json"),
    }


def _response(provider: ConnectorType, item: str) -> dict[str, object]:
    start = "2027-01-04T09:00:00" if item == "master" else "2027-01-11T09:00:00"
    end = "2027-01-04T10:00:00" if item == "master" else "2027-01-11T10:00:00"
    if provider == ConnectorType.GOOGLE_CALENDAR:
        return {
            "id": item,
            "summary": "Synthetic",
            "start": {"dateTime": start + "+01:00", "timeZone": "Europe/Paris"},
            "end": {"dateTime": end + "+01:00", "timeZone": "Europe/Paris"},
            **(
                {"recurrence": ["RRULE:FREQ=WEEKLY"]}
                if item == "master"
                else {"recurringEventId": "master"}
            ),
        }
    return {
        "id": item,
        "subject": "Synthetic",
        "start": {"dateTime": start, "timeZone": "Europe/Paris"},
        "end": {"dateTime": end, "timeZone": "Europe/Paris"},
        **(
            {
                "recurrence": {
                    "pattern": {"type": "weekly", "interval": 1, "daysOfWeek": ["monday"]},
                    "range": {"type": "noEnd", "startDate": "2027-01-04"},
                }
            }
            if item == "master"
            else {"seriesMasterId": "master"}
        ),
    }


@pytest.mark.parametrize(
    "provider", [ConnectorType.GOOGLE_CALENDAR, ConnectorType.MICROSOFT_CALENDAR]
)
@pytest.mark.parametrize("scope", [None, "series"])
@pytest.mark.parametrize("operation", ["update", "delete"])
async def test_confirmed_scope_is_the_actual_native_http_target(
    provider: ConnectorType, scope: str | None, operation: str
) -> None:
    client = _client(provider)
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return (
            httpx.Response(204)
            if request.method == "DELETE"
            else httpx.Response(200, json=_response(provider, request.url.path.rsplit("/", 1)[-1]))
        )

    content = _content(client, scope)
    if operation == "update":
        content.update(
            summary="Changed",
            moves_series=True,
            timezone="Europe/Paris",
            start_datetime="2027-01-11T10:15:00",
            end_datetime="2027-01-11T11:00:00",
        )
    callback = execute_event_update_draft if operation == "update" else execute_event_delete_draft
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        client._http_client = http
        with (
            patch.object(client, "_rate_limit", AsyncMock()),
            patch.object(client, "_is_circuit_breaker_enabled", return_value=False),
            patch(
                "src.domains.connectors.provider_resolver.resolve_client_for_category",
                AsyncMock(return_value=(client, provider)),
            ),
        ):
            result = await callback(content, client.user_id, MagicMock())
    assert result["success"] is True
    writes = [request for request in requests if request.method != "GET"]
    assert len(writes) == 1
    expected = "master" if scope == "series" else "occurrence"
    assert writes[0].url.path.endswith("/events/" + expected)
    if operation == "update":
        body = json.loads(writes[0].content)
        day = "2027-01-04" if scope == "series" else "2027-01-11"
        assert body["start"]["dateTime"].startswith(day + "T10:15")
        assert body["start"]["timeZone"] == "Europe/Paris"


@pytest.mark.parametrize("status", [403, 404])
async def test_failed_target_read_sends_no_delete(status: int) -> None:
    client = _client(ConnectorType.GOOGLE_CALENDAR)
    methods: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        methods.append(request.method)
        return httpx.Response(
            status, json={"error": {"code": status, "message": "private fixture"}}
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        client._http_client = http
        with (
            patch.object(client, "_rate_limit", AsyncMock()),
            patch.object(client, "_is_circuit_breaker_enabled", return_value=False),
            patch(
                "src.domains.connectors.provider_resolver.resolve_client_for_category",
                AsyncMock(return_value=(client, client.connector_type)),
            ),
        ):
            with pytest.raises(ConnectorAPIError):
                await execute_event_delete_draft(
                    _content(client, None), client.user_id, MagicMock()
                )
    assert methods == ["GET"]


@pytest.mark.parametrize("language", ["en", "fr", "de", "es", "it", "zh-CN"])
async def test_legacy_refusal_is_failed_in_real_dispatcher_ledger_and_card(
    language: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(ConnectorType.GOOGLE_CALENDAR)
    registry: dict[str, draft_executor_types.ExecutorFn] = {}
    monkeypatch.setattr(draft_executor, "EXECUTOR_REGISTRY", registry)
    monkeypatch.setattr(draft_executor_types, "EXECUTOR_REGISTRY", registry)
    monkeypatch.setattr(draft_executor_registry, "EXECUTOR_REGISTRY", registry)
    draft_executor_types.register_executor("event_delete", execute_event_delete_draft)
    ledger = MagicMock(
        claim=AsyncMock(return_value=ClaimTicket(uuid4(), uuid4())), close=AsyncMock()
    )
    monkeypatch.setattr(effect_runtime, "_LEDGER", ledger)
    sync = AsyncMock(wraps=draft_executor._sync_tcm_after_draft_execution)
    monkeypatch.setattr(draft_executor, "_sync_tcm_after_draft_execution", sync)
    monkeypatch.setattr(
        "src.domains.connectors.provider_resolver.resolve_client_for_category",
        AsyncMock(return_value=(client, client.connector_type)),
    )
    with installed_runtime_context(user_id=client.user_id, deps=object()):
        result = await draft_executor.execute_draft_if_confirmed(
            {
                "action": "confirm",
                "draft_id": "old",
                "draft_type": "event_delete",
                "draft_content": {"event_id": "occurrence", "calendar_id": "primary"},
            },
            {"configurable": {"thread_id": "test-conversation"}},
            "calendar-proof",
            language,
        )
    assert result is not None and result.success is False
    assert result.result_data is not None and result.result_data["error_code"] == "STALE_STATE"
    assert result.error == get_draft_refusal_message("STALE_STATE", language)
    assert result.error != get_draft_refusal_message(None, language)
    sync.assert_not_awaited()
    ledger.close.assert_awaited_once()
    assert ledger.close.await_args is not None
    assert ledger.close.await_args.kwargs["outcome"].succeeded is False


@pytest.mark.parametrize("scope", [None, "occurrence", "series"])
async def test_caldav_shared_uid_never_deletes_a_resource_for_one_occurrence(
    scope: str | None,
) -> None:
    """Use the real UID lookup, normalizer and CalDAV delete; only DAV I/O is fake."""
    resources: list[MagicMock] = []
    for day in ("20270104", "20270111"):
        resources.append(
            MagicMock(
                vobject_instance=vobject.readOne(
                    "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\n"
                    "UID:series-uid\r\nSUMMARY:Synthetic\r\n"
                    f"DTSTART:{day}T090000Z\r\nDTEND:{day}T100000Z\r\n"
                    f"RECURRENCE-ID:{day}T090000Z\r\n"
                    "END:VEVENT\r\nEND:VCALENDAR\r\n"
                ),
                url="https://calendar.example.test/series.ics",
                delete=AsyncMock(),
            )
        )
    first, second = (normalize_vevent(resource) for resource in resources)
    assert first["id"] == second["id"]
    assert first["originalStartTime"] != second["originalStartTime"]
    client = AppleCalendarClient(
        uuid4(),
        AppleCredentials(apple_id="synthetic@example.org", app_password="unused"),
        MagicMock(),
    )
    source = capture_source_target(
        client,
        client.connector_type,
        item_id=second["id"],
        container_id="https://calendar.example.test/a/",
    )
    remote = MagicMock(search=AsyncMock(return_value=[resources[0]]))
    with (
        patch.object(client, "_get_calendar", AsyncMock(return_value=remote)),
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
        result = await execute_event_delete_draft(
            {
                "event_id": second["id"],
                "calendar_id": "https://calendar.example.test/a/",
                "scope": scope,
                "source_target": source.model_dump(mode="json"),
            },
            client.user_id,
            MagicMock(),
        )
    assert result["success"] is (scope == "series")
    assert resources[0].delete.await_count == (1 if scope == "series" else 0)
    resources[1].delete.assert_not_awaited()
