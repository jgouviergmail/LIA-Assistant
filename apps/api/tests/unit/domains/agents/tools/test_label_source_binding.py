"""A label deletion cannot change account or add a child after its preview."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.domains.agents.draft_source import SourceTargetChangedError
from src.domains.agents.tools.labels_tools import DeleteLabelDraftTool, execute_label_delete_draft
from src.domains.connectors.clients.google_gmail_client import GoogleGmailClient
from src.domains.connectors.schemas import ConnectorCredentials
from tests.helpers.draft_sources import assert_private_draft_sources

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("change", [None, "missing", "account", "parent", "child"])
async def test_label_children_are_the_exact_previewed_records(change: str | None) -> None:
    user = uuid4()
    credentials = ConnectorCredentials(
        access_token="synthetic",
        account_binding="shown",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    client = GoogleGmailClient(user, credentials, MagicMock())
    with (
        patch.object(
            client,
            "resolve_label_with_disambiguation",
            AsyncMock(
                return_value={"resolved": True, "label": {"id": "parent", "name": "Synthetic"}}
            ),
        ),
        patch.object(
            client,
            "get_sublabels",
            AsyncMock(
                return_value=[
                    {"id": "child1", "name": "Synthetic/First"},
                    {"id": "child2", "name": "Synthetic/Second"},
                ]
            ),
        ),
    ):
        tool = DeleteLabelDraftTool()
        raw = await tool.execute_api_call(client, user, label_name="Synthetic", children_only=True)
        output = tool.format_registry_response(raw)
    content = next(iter(output.registry_updates.values())).payload["content"]
    assert_private_draft_sources(output)
    assert isinstance(content, dict) and isinstance(content.get("source_target"), dict)
    if change == "missing":
        content.pop("source_target")
    elif change == "account":
        client.credentials.account_binding = "other"
    elif change == "parent":
        content["label_id"] = "other"
    elif change == "child":
        content["sublabels"][1]["id"] = "other"
    deletion = AsyncMock(return_value=None)
    close = AsyncMock(wraps=client.close)
    service = MagicMock(get_connector_credentials=AsyncMock(return_value=credentials))
    deps = MagicMock(get_connector_service=AsyncMock(return_value=service))
    with (
        patch(
            "src.domains.agents.tools.label_draft_execution.GoogleGmailClient", return_value=client
        ),
        patch.object(client, "delete_label", deletion),
        patch.object(client, "close", close),
    ):
        if change is None:
            result = await execute_label_delete_draft(content, user, deps)
            assert result["success"] is True and result["deleted_count"] == 2
            assert [call.args[0] for call in deletion.await_args_list] == ["child1", "child2"]
        else:
            with pytest.raises(SourceTargetChangedError):
                await execute_label_delete_draft(content, user, deps)
            deletion.assert_not_awaited()
    close.assert_awaited_once()
