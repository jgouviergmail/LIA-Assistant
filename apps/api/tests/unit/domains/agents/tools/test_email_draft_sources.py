"""A mailbox draft reaches only the account and message its preview actually read."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.domains.agents.draft_source import SourceTargetChangedError
from src.domains.agents.tools import email_draft_execution as execution
from src.domains.agents.tools.emails_tools import (
    DeleteEmailDraftTool,
    ForwardEmailDraftTool,
    ReplyEmailDraftTool,
    SendEmailDraftTool,
)
from src.domains.connectors.clients.google_gmail_client import GoogleGmailClient
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import ConnectorCredentials

pytestmark = pytest.mark.unit


def _client(binding: str = "shown-account") -> GoogleGmailClient:
    return GoogleGmailClient(
        uuid4(),
        ConnectorCredentials(
            access_token="synthetic",
            refresh_token="unused",
            account_binding=binding,
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        ),
        MagicMock(),
    )


async def _preview(client: GoogleGmailClient, action: str) -> dict[str, object]:
    tool = {
        "send": SendEmailDraftTool(),
        "reply": ReplyEmailDraftTool(),
        "forward": ForwardEmailDraftTool(),
        "delete": DeleteEmailDraftTool(),
    }[action]
    with (
        patch.object(
            client,
            "get_message",
            AsyncMock(
                return_value={"id": "shown", "from": "sender@example.test", "subject": "Synthetic"}
            ),
        ),
        patch.object(client, "get_own_address", AsyncMock(return_value="owner@example.test")),
        patch(
            "src.domains.agents.tools.emails_tools.reply_words",
            AsyncMock(return_value=("Words", None)),
        ),
        patch("src.domains.agents.tools.email_files.read_signature", AsyncMock(return_value=None)),
    ):
        raw = await tool.execute_api_call(
            client,
            client.user_id,
            message_id="shown",
            to="target@example.test",
            subject="Synthetic",
            body="Words",
        )
        output = tool.format_registry_response(raw)
    content = next(iter(output.registry_updates.values())).payload["content"]
    assert isinstance(content, dict)
    return content


@pytest.mark.parametrize("action", ["send", "reply", "forward", "delete"])
@pytest.mark.parametrize("change", [None, "account", "provider", "missing", "item"])
async def test_confirmed_mailbox_act_is_bound_before_external_send(
    action: str, change: str | None
) -> None:
    shown = _client()
    content = await _preview(shown, action)
    source = content.get("source_target")
    assert isinstance(source, dict)
    assert ("item_id" in source) == (action != "send")
    client = _client("different") if change == "account" else shown
    provider = ConnectorType.MICROSOFT_OUTLOOK if change == "provider" else shown.connector_type
    if change == "missing":
        content.pop("source_target")
    if change == "item" and action != "send":
        content["message_id"] = "different"
    body = AsyncMock(return_value={"id": "created"})
    function = {
        "send": execution.execute_email_draft,
        "reply": execution.execute_email_reply_draft,
        "forward": execution.execute_email_forward_draft,
        "delete": execution.execute_email_delete_draft,
    }[action]
    method = {
        "send": "send_email",
        "reply": "reply_email",
        "forward": "forward_email",
        "delete": "trash_email",
    }[action]
    with (
        patch(
            "src.domains.connectors.provider_resolver.resolve_client_for_category",
            AsyncMock(return_value=(client, provider)),
        ),
        patch.object(client, method, body),
    ):
        if change is None or (change == "item" and action == "send"):
            result = await function(content, shown.user_id, object())
            assert result["success"] is True
            body.assert_awaited_once()
        else:
            with pytest.raises(SourceTargetChangedError):
                await function(content, shown.user_id, object())
            body.assert_not_awaited()


async def test_a_confirmed_deletion_leaves_the_inbox_analysis_at_once() -> None:
    # Owner request 2026-12-03: whoever deletes a mail, the analysed mails lose it at once.
    from src.core.content_source import content_source_binding
    from src.domains.shared.inbox_moves import InboxMoves, install_inbox_listener

    heard: list[InboxMoves] = []

    async def listener(moves: InboxMoves) -> None:
        heard.append(moves)

    install_inbox_listener(listener)
    client = _client()
    content = await _preview(client, "delete")
    with (
        patch(
            "src.domains.connectors.provider_resolver.resolve_client_for_category",
            AsyncMock(return_value=(client, client.connector_type)),
        ),
        patch.object(client, "trash_email", AsyncMock(return_value={"id": "shown"})),
    ):
        await execution.execute_email_delete_draft(content, client.user_id, object())

    binding = content_source_binding(client)
    assert heard == [InboxMoves(client.user_id, "google_gmail", binding, left=("shown",))]
