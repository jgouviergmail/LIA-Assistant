"""The real document window's terminal cursor agrees with the published contract."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest

from src.domains.agents.documents.catalogue_manifests import read_user_document_catalogue_manifest
from src.domains.agents.drive.catalogue_manifests import read_document_catalogue_manifest
from src.domains.agents.registry.agent_registry import AgentRegistry
from src.domains.agents.services.smart_catalogue_service import SmartCatalogueService
from src.domains.agents.tools import workspace_docs_tools
from src.domains.connectors.clients.google_drive_client import GoogleDriveClient

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("text,offset", [("", 0), ("hello", 0), ("hello", 5), ("hello", 50)])
async def test_terminal_provider_window_is_nullable_in_the_planner(
    text: str, offset: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = MagicMock(spec=GoogleDriveClient)
    client.get_file_metadata = AsyncMock(
        return_value={
            "id": "document-one",
            "name": "Document",
            "mimeType": "application/vnd.google-apps.document",
        }
    )
    document_client = MagicMock()
    document_client.read_text = AsyncMock(return_value={"title": "Document", "content": text})

    @asynccontextmanager
    async def opened(_client: GoogleDriveClient, _user_id: UUID) -> AsyncIterator[MagicMock]:
        yield document_client

    monkeypatch.setattr(workspace_docs_tools, "documents_of", opened)
    monkeypatch.setattr(workspace_docs_tools, "read_window_budget", lambda: 1000)
    tool = workspace_docs_tools.ReadDocumentTool()
    actual = await tool.execute_api_call(client, uuid4(), file_id="document-one", offset=offset)
    output = tool.format_registry_response(actual)
    assert output.success and output.structured_data["next_offset"] is None
    assert output.structured_data["content"] == text[min(offset, len(text)) :]
    document_client.read_text.assert_awaited_once_with("document-one")

    published = SmartCatalogueService(AgentRegistry())._manifest_to_dict(
        read_document_catalogue_manifest
    )
    cursor = [item for item in published["output_contracts"] if item["path"] == "next_offset"]
    assert cursor == [{"path": "next_offset", "nullable": True}]
    # The existing knowledge-space reader is the companion contract, not an integer fallback.
    rag_cursor = next(
        item for item in read_user_document_catalogue_manifest.outputs if item.path == "next_offset"
    )
    assert rag_cursor.nullable
