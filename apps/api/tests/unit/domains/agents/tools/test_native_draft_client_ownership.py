"""A confirmed native draft releases its newly resolved client on every terminal path."""

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.domains.agents.draft_source import (
    SourceTargetChangedError,
    capture_source_destination,
    capture_source_target,
)
from src.domains.agents.tools import calendar_draft_execution as calendar
from src.domains.agents.tools import email_draft_execution as email
from src.domains.connectors.clients.google_calendar_client import GoogleCalendarClient
from src.domains.connectors.clients.google_gmail_client import GoogleGmailClient
from src.domains.connectors.schemas import ConnectorCredentials

pytestmark = pytest.mark.unit

_CALLS = {
    "event": (calendar.execute_event_draft, "create_event"),
    "event_update": (calendar.execute_event_update_draft, "update_event"),
    "event_delete": (calendar.execute_event_delete_draft, "delete_event"),
    "event_answer": (calendar.execute_event_answer_draft, "respond_to_event"),
    "email": (email.execute_email_draft, "send_email"),
    "email_reply": (email.execute_email_reply_draft, "reply_email"),
    "email_forward": (email.execute_email_forward_draft, "forward_email"),
    "email_delete": (email.execute_email_delete_draft, "trash_email"),
}


@pytest.mark.parametrize("kind", tuple(_CALLS))
@pytest.mark.parametrize("ending", ["success", "source_changed", "cancelled", "provider_refusal"])
async def test_the_newly_resolved_client_is_closed(kind: str, ending: str) -> None:
    user = uuid4()
    credentials = ConnectorCredentials(
        access_token="synthetic",
        refresh_token="unused",
        account_binding="shown",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    client = (GoogleCalendarClient if kind.startswith("event") else GoogleGmailClient)(
        user, credentials, MagicMock()
    )
    container = "calendar@example.test" if kind.startswith("event") else None
    proof = (
        capture_source_destination(client, client.connector_type, container_id=container)
        if kind in ("event", "email")
        else capture_source_target(
            client, client.connector_type, item_id="shown", container_id=container
        )
    )
    content: dict[str, object] = {
        "summary": "Synthetic",
        "start_datetime": "2027-01-04T09:00:00",
        "end_datetime": "2027-01-04T10:00:00",
        "timezone": "Europe/Paris",
        "calendar_id": container,
        "event_id": "shown",
        "message_id": "shown",
        "response": "accepted",
        "to": "recipient@example.test",
        "body": "Words",
        "subject": "Synthetic",
        "source_target": proof.model_dump(mode="json"),
    }
    if ending == "source_changed":
        content.pop("source_target")
    operation, method = _CALLS[kind]
    effect = AsyncMock(return_value={"id": "done"})
    if ending == "cancelled":
        effect.side_effect = asyncio.CancelledError()
    if ending == "provider_refusal":
        effect.side_effect = RuntimeError("provider refused")
    close = AsyncMock(wraps=client.close)
    with (
        patch(
            "src.domains.connectors.provider_resolver.resolve_client_for_category",
            AsyncMock(return_value=(client, client.connector_type)),
        ),
        patch.object(client, method, effect),
        patch.object(client, "close", close),
        patch.object(client, "get_event", AsyncMock(return_value={"id": "shown"}), create=True),
    ):
        if ending == "cancelled":
            with pytest.raises(asyncio.CancelledError):
                await operation(content, user, object())
        elif ending == "provider_refusal":
            with pytest.raises(RuntimeError):
                await operation(content, user, object())
        elif ending == "source_changed" and kind not in ("event_update", "event_delete"):
            with pytest.raises(SourceTargetChangedError):
                await operation(content, user, object())
        else:
            result = await operation(content, user, object())
            assert result["success"] is (ending == "success")
    close.assert_awaited_once()
    if ending == "source_changed":
        effect.assert_not_awaited()
