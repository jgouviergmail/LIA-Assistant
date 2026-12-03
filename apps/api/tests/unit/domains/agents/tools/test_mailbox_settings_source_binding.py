"""Mailbox settings preserve their actual account and selected records until confirmation."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from langchain_core.tools import BaseTool
from langgraph.store.memory import InMemoryStore

from src.domains.agents.draft_source import SourceTargetChangedError
from src.domains.agents.tools import mailbox_settings_tools as tools
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.connectors.active_client import ActiveClient
from src.domains.connectors.clients.google_gmail_client import GoogleGmailClient
from src.domains.connectors.clients.google_gmail_settings_client import GoogleGmailSettingsClient
from src.domains.connectors.clients.microsoft_outlook_client import MicrosoftOutlookClient
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import ConnectorCredentials
from tests.helpers.draft_sources import assert_private_draft_sources
from tests.helpers.runtime_context import installed_runtime_context, make_tool_runtime

pytestmark = pytest.mark.unit


async def test_invalid_responder_content_never_opens_or_refreshes_a_provider() -> None:
    user = uuid4()
    registered = tools.set_vacation_responder_tool
    assert isinstance(registered, BaseTool)
    with (
        patch.object(tools, "open_active_client") as opened,
        patch(
            "src.domains.agents.tools.runtime_helpers.get_user_preferences",
            AsyncMock(return_value=("UTC", "en", "en-US")),
        ),
        installed_runtime_context(user_id=user),
    ):
        output = await registered.ainvoke(
            {
                "enable": True,
                "body": "",
                "runtime": make_tool_runtime(user_id=user, store=InMemoryStore()),
            }
        )
    assert isinstance(output, UnifiedToolOutput) and output.error_code == "vacation_body_required"
    opened.assert_not_called()


@pytest.mark.parametrize("provider", [ConnectorType.GOOGLE_GMAIL, ConnectorType.MICROSOFT_OUTLOOK])
@pytest.mark.parametrize("kind", ["vacation", "create", "delete"])
@pytest.mark.parametrize("change", [None, "missing", "account", "record"])
async def test_preview_and_confirmation_use_the_same_mailbox(
    provider: ConnectorType, kind: str, change: str | None
) -> None:
    user = uuid4()
    credentials = ConnectorCredentials(
        access_token="synthetic",
        account_binding="shown",
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    mailbox = (
        GoogleGmailClient if provider is ConnectorType.GOOGLE_GMAIL else MicrosoftOutlookClient
    )(user, credentials, MagicMock())
    settings = (
        GoogleGmailSettingsClient(user, credentials, MagicMock())
        if provider is ConnectorType.GOOGLE_GMAIL
        else mailbox
    )

    @asynccontextmanager
    async def opened(*args: object, **kwargs: object) -> AsyncIterator[ActiveClient]:
        try:
            yield ActiveClient(mailbox, provider, None)
        finally:
            await mailbox.close()

    with (
        patch.object(tools, "open_active_client", opened, create=True),
        patch(
            "src.domains.connectors.clients.mailbox_settings.GoogleGmailSettingsClient",
            return_value=settings,
        ),
        patch.object(mailbox, "list_labels", AsyncMock(return_value={"label": "Synthetic"})),
        patch.object(
            settings,
            "list_filters",
            AsyncMock(
                return_value={
                    "filter": [{"id": "filter", "criteria": {"from": "example.org"}, "action": {}}]
                }
            ),
        ),
        patch(
            "src.domains.agents.tools.runtime_helpers.get_user_preferences",
            AsyncMock(return_value=("UTC", "en", "en-US")),
        ),
        installed_runtime_context(user_id=user),
    ):
        if kind == "vacation":
            registered = tools.set_vacation_responder_tool
            assert isinstance(registered, BaseTool)
            output = await registered.ainvoke(
                {"enable": False, "runtime": make_tool_runtime(user_id=user, store=InMemoryStore())}
            )
        else:
            tool = (
                tools.CreateEmailFilterTool() if kind == "create" else tools.DeleteEmailFilterTool()
            )
            raw = await tool.execute_api_call(
                mailbox, user, from_sender="example.org", label_name="Synthetic", filter_id="filter"
            )
            output = tool.format_registry_response(raw)
    assert isinstance(output, UnifiedToolOutput)
    assert_private_draft_sources(output)
    content = next(iter(output.registry_updates.values())).payload["content"]
    assert isinstance(content, dict) and isinstance(content.get("source_target"), dict)
    if change == "missing":
        content.pop("source_target")
    elif change == "account":
        credentials.account_binding = "changed"
    elif change == "record":
        if kind == "vacation":
            content["source_target"]["provider"] = ConnectorType.APPLE_EMAIL.value
        else:
            content["label_id" if kind == "create" else "filter_id"] = "changed"
    act = AsyncMock(return_value={"id": "done"})
    method = {"vacation": "update_vacation", "create": "create_filter", "delete": "delete_filter"}[
        kind
    ]
    execute = {
        "vacation": tools.execute_vacation_responder_draft,
        "create": tools.execute_email_filter_draft,
        "delete": tools.execute_email_filter_delete_draft,
    }[kind]
    with (
        patch.object(tools, "open_active_client", opened, create=True),
        patch(
            "src.domains.connectors.clients.mailbox_settings.GoogleGmailSettingsClient",
            return_value=settings,
        ),
        patch.object(settings, method, act),
    ):
        if change is None:
            result = await execute(content, user, MagicMock())
            assert result["success"] is True
            act.assert_awaited_once()
        else:
            with pytest.raises(SourceTargetChangedError):
                await execute(content, user, MagicMock())
            act.assert_not_awaited()
