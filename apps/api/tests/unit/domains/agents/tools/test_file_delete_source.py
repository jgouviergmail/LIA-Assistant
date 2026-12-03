"""A file preview binds the confirmed trash operation to the source actually shown."""

import asyncio
from functools import partial
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest
from langchain_core.tools import BaseTool

from src.core.i18n_draft_refusals import get_draft_refusal_message
from src.core.tool_outcome import error_code_of
from src.domains.agents.drafts.models import Draft, DraftType
from src.domains.agents.effects import runtime as effect_runtime
from src.domains.agents.effects.runtime import ClaimTicket
from src.domains.agents.registry.semantic_inventory import collect_static_manifests
from src.domains.agents.services import (
    draft_executor,
    draft_executor_registry,
    draft_executor_types,
)
from src.domains.agents.tools import drive_tools
from src.domains.agents.tools.exceptions import ToolValidationError
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.react_tool_wrapper import compose_tool_message
from src.domains.connectors import provider_resolver
from src.domains.connectors.clients.google_drive_client import GoogleDriveClient
from src.domains.connectors.clients.microsoft_onedrive_client import MicrosoftOneDriveClient
from src.domains.connectors.models import ConnectorType
from tests.helpers.runtime_context import installed_runtime_context, make_tool_runtime

pytestmark = pytest.mark.unit
_USER = UUID("00000000-0000-4000-8000-000000000001")


def _client(provider: ConnectorType, account: str = "synthetic-account") -> MagicMock:
    cls = GoogleDriveClient if provider == ConnectorType.GOOGLE_DRIVE else MicrosoftOneDriveClient
    client = MagicMock(spec=cls)
    client.user_id = _USER
    client.connector_type = provider
    client.credentials = SimpleNamespace(account_binding=account)
    client.get_file_metadata = AsyncMock(return_value={"id": "one", "name": "Document"})
    client._make_request = AsyncMock(return_value={})
    client.delete_file = AsyncMock(side_effect=partial(cls.delete_file, client))
    return client


async def _preview(
    client: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> tuple[Draft, UnifiedToolOutput]:
    producer = drive_tools._delete_file_draft_tool_instance

    async def prepare(*, runtime: object, file_id: str) -> UnifiedToolOutput:
        raw = await producer.execute_api_call(client, _USER, file_id=file_id)
        return producer.format_registry_response(raw)

    monkeypatch.setattr(producer, "execute", AsyncMock(side_effect=prepare))
    runtime = make_tool_runtime()
    tool = drive_tools.delete_file_tool
    assert isinstance(tool, BaseTool)
    with installed_runtime_context(runtime.context):
        output = await tool.ainvoke({"file_id": "one", "runtime": runtime})
    assert isinstance(output, UnifiedToolOutput) and output.success
    assert output.metadata["requires_confirmation"] is True
    item = next(iter(output.registry_updates.values()))
    draft = Draft(id=item.id, type=DraftType.FILE_DELETE, content=item.payload["content"])
    restored = Draft.model_validate_json(draft.model_dump_json())
    assert restored == draft
    return restored, output


def test_file_delete_is_declared_as_a_draft_in_the_native_catalogue() -> None:
    matching = [item for item in collect_static_manifests() if item.name == "delete_file_tool"]
    assert len(matching) == 1
    assert matching[0].mutation_policy == "draft"


@pytest.mark.parametrize("provider", [ConnectorType.GOOGLE_DRIVE, ConnectorType.MICROSOFT_ONEDRIVE])
async def test_confirmation_uses_the_real_recoverable_provider_operation(
    provider: ConnectorType, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(provider)
    draft, output = await _preview(client, monkeypatch)
    client.delete_file.assert_not_awaited()
    assert draft.content.get("source_target") is not None
    message = compose_tool_message(output, tool_name="delete_file_tool")
    assert "source_target" not in message and "synthetic-account" not in message
    resolver = AsyncMock(return_value=(client, provider))
    monkeypatch.setattr(provider_resolver, "resolve_client_for_category", resolver)
    result = await drive_tools.execute_file_delete_draft(draft.content, _USER, None)
    assert result["success"] is True
    client.delete_file.assert_awaited_once_with("one")
    request = client._make_request.call_args
    if provider == ConnectorType.GOOGLE_DRIVE:
        assert request.args[:2] == ("PATCH", "/files/one")
        assert request.kwargs["json_data"] == {"trashed": True}
    else:
        assert request.args == ("DELETE", "/me/drive/items/one")


@pytest.mark.parametrize("change", ["provider", "account", "target", "missing", "malformed"])
async def test_changed_or_unproven_source_never_reaches_the_provider_mutation(
    change: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = _client(ConnectorType.GOOGLE_DRIVE)
    draft, _ = await _preview(original, monkeypatch)
    current = original
    if change == "provider":
        current = _client(ConnectorType.MICROSOFT_ONEDRIVE)
    elif change == "account":
        current = _client(ConnectorType.GOOGLE_DRIVE, "different-account")
    elif change == "target":
        draft = draft.mark_modified({**draft.content, "file_id": "two"})
    elif change == "missing":
        draft.content.pop("source_target", None)
    else:
        draft.content["source_target"] = {"provider": "invented"}
    monkeypatch.setattr(
        provider_resolver,
        "resolve_client_for_category",
        AsyncMock(return_value=(current, current.connector_type)),
    )
    result = await drive_tools.execute_file_delete_draft(draft.content, _USER, None)
    assert result["success"] is False and error_code_of(result) == "STALE_STATE"
    original.delete_file.assert_not_awaited()
    current.delete_file.assert_not_awaited()


async def test_preview_without_a_credential_scope_refuses_before_creating_a_draft() -> None:
    client = _client(ConnectorType.GOOGLE_DRIVE, "")
    with pytest.raises(ToolValidationError):
        await drive_tools.DeleteFileDraftTool().execute_api_call(client, _USER, file_id="one")


async def test_provider_false_is_not_announced_as_success(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(ConnectorType.GOOGLE_DRIVE)
    draft, _ = await _preview(client, monkeypatch)
    client.delete_file = AsyncMock(return_value=False)
    monkeypatch.setattr(
        provider_resolver,
        "resolve_client_for_category",
        AsyncMock(return_value=(client, client.connector_type)),
    )
    result = await drive_tools.execute_file_delete_draft(draft.content, _USER, None)
    assert result["success"] is False
    assert error_code_of(result) == "EXTERNAL_API_ERROR"


def _confirmation(
    client: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> tuple[MagicMock, AsyncMock]:
    registry: dict[str, draft_executor_types.ExecutorFn] = {}
    monkeypatch.setattr(draft_executor, "EXECUTOR_REGISTRY", registry)
    monkeypatch.setattr(draft_executor_registry, "EXECUTOR_REGISTRY", registry)
    monkeypatch.setattr(draft_executor_types, "EXECUTOR_REGISTRY", registry)
    draft_executor_types.register_executor("file_delete", drive_tools.execute_file_delete_draft)
    ledger = MagicMock(
        claim=AsyncMock(return_value=ClaimTicket(uuid4(), uuid4())),
        close=AsyncMock(),
        abandon=AsyncMock(),
        close_failure=AsyncMock(),
    )
    monkeypatch.setattr(effect_runtime, "_LEDGER", ledger)
    sync = AsyncMock(wraps=draft_executor._sync_tcm_after_draft_execution)
    monkeypatch.setattr(draft_executor, "_sync_tcm_after_draft_execution", sync)
    monkeypatch.setattr(
        provider_resolver,
        "resolve_client_for_category",
        AsyncMock(return_value=(client, client.connector_type)),
    )
    return ledger, sync


@pytest.mark.parametrize("language", ["en", "fr", "de", "es", "it", "zh-CN"])
@pytest.mark.parametrize("cause", ["legacy", "provider_refusal"])
async def test_real_confirmation_ledger_and_card_agree_on_file_refusal(
    language: str, cause: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _client(ConnectorType.GOOGLE_DRIVE)
    draft, _ = await _preview(client, monkeypatch)
    if cause == "legacy":
        draft.content.pop("source_target")
        code = "STALE_STATE"
    else:
        client.delete_file = AsyncMock(return_value=False)
        code = "EXTERNAL_API_ERROR"
    ledger, sync = _confirmation(client, monkeypatch)
    with installed_runtime_context(user_id=_USER, deps=object()):
        result = await draft_executor.execute_draft_if_confirmed(
            {
                "action": "confirm",
                "draft_id": draft.id,
                "draft_type": "file_delete",
                "draft_content": draft.content,
            },
            {"configurable": {"thread_id": "test-conversation"}},
            "file-proof",
            language,
        )
    assert result is not None and result.success is False
    assert error_code_of(result.result_data) == code
    assert result.error == get_draft_refusal_message(code, language)
    assert result.to_agent_result()["status"] == "error"
    assert "source_target" not in result.to_agent_result()["message"]
    sync.assert_not_awaited()
    ledger.close.assert_awaited_once()
    assert ledger.close.await_args is not None
    outcome = ledger.close.await_args.kwargs["outcome"]
    assert outcome.succeeded is False and error_code_of(outcome.payload) == code
    if cause == "legacy":
        client.delete_file.assert_not_awaited()


async def test_cancelled_provider_call_closes_as_abandoned_and_never_retries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _client(ConnectorType.GOOGLE_DRIVE)
    draft, _ = await _preview(client, monkeypatch)
    client.delete_file = AsyncMock(side_effect=asyncio.CancelledError)
    ledger, sync = _confirmation(client, monkeypatch)
    with (
        installed_runtime_context(user_id=_USER, deps=object()),
        pytest.raises(asyncio.CancelledError),
    ):
        await draft_executor.execute_draft_if_confirmed(
            {
                "action": "confirm",
                "draft_id": draft.id,
                "draft_type": "file_delete",
                "draft_content": draft.content,
            },
            {"configurable": {"thread_id": "test-conversation"}},
            "file-proof",
            "en",
        )
    client.delete_file.assert_awaited_once()
    ledger.abandon.assert_awaited_once()
    ledger.close.assert_not_awaited()
    sync.assert_not_awaited()
