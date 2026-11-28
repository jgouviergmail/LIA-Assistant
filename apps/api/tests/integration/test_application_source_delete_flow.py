"""Actual native draft/HITL execution authorizes source and document removal once in both runtime modes."""

import asyncio
from contextlib import asynccontextmanager
from unittest.mock import patch

import pytest
from langgraph.store.memory import InMemoryStore
from sqlalchemy import select

from src.core.config import settings
from src.domains.agents.application.command_service import CommandRejected
from src.domains.agents.application.draft_execution import execute_application_action_draft
from src.domains.agents.application.draft_models import ApplicationActionDraftContent
from src.domains.agents.services import draft_executor
from src.domains.agents.tools import application_source_delete_tools
from src.domains.rag_spaces.models import RAGDocument, RAGDriveSource, RAGMailSource, RAGSpace
from src.domains.rag_spaces.storage_paths import stored_file_path
from tests.helpers.committed_account_session import async_session as async_session
from tests.helpers.runtime_context import make_tool_runtime
from tests.integration.application_runtime_context import installed_runtime_context

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("agent_registry")]


@pytest.mark.parametrize("mode", ["pipeline", "react"])
@pytest.mark.parametrize("kind", ["drive", "mail"])
@pytest.mark.parametrize("confirmed", [False, True])
async def test_native_source_removal_needs_actual_approval_and_publishes_once(
    async_session, test_user, monkeypatch, tmp_path, mode, kind, confirmed
):
    monkeypatch.setattr(settings, "application_tools_enabled", True)
    monkeypatch.setattr(settings, "rag_spaces_enabled", True)
    monkeypatch.setattr(settings, "rag_spaces_storage_path", str(tmp_path))
    owner = test_user.id
    space = RAGSpace(user_id=owner, name="Destination")
    async_session.add(space)
    await async_session.flush()
    space_id = space.id
    model = RAGDriveSource if kind == "drive" else RAGMailSource
    names = (
        {"folder_id": "folder", "folder_name": "Folder"}
        if kind == "drive"
        else {"label_id": "Label_1", "label_name": "Label"}
    )
    source = model(user_id=owner, space_id=space_id, **names)
    async_session.add(source)
    await async_session.commit()
    source_id = source.id
    document = RAGDocument(
        user_id=owner,
        space_id=space_id,
        filename="confirmed.txt",
        original_filename="Owned document",
        content_type="text/plain",
        file_size=3,
        status="ready",
        **{"drive_source_id" if kind == "drive" else "mail_source_id": source_id},
    )
    async_session.add(document)
    await async_session.commit()
    document_id = document.id
    path = stored_file_path(owner, space_id, document.filename)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"old")

    @asynccontextmanager
    async def database():
        try:
            yield async_session
            await async_session.commit()
        except BaseException:
            await async_session.rollback()
            raise

    for module in ("command_service", "draft_execution"):
        monkeypatch.setattr(f"src.domains.agents.application.{module}.get_db_context", database)
    monkeypatch.setattr(application_source_delete_tools, "get_db_context", database)
    monkeypatch.setattr("src.infrastructure.database.session.get_db_context", database)
    events = asyncio.Queue()
    with installed_runtime_context(
        user_id=owner, deps=object(), execution_mode=mode, side_channel_queue=events
    ):
        proposal = await application_source_delete_tools.delete_lia_knowledge_source_tool.coroutine(
            request={"space_id": space_id, "source_id": source_id, "kind": kind},
            runtime=make_tool_runtime(
                user_id=owner, store=InMemoryStore(), execution_mode=mode, side_channel_queue=events
            ),
        )
        assert proposal.success and proposal.metadata["requires_confirmation"]
        item = next(iter(proposal.registry_updates.values()))
        draft = ApplicationActionDraftContent.model_validate(item.payload["content"])
        assert (
            await async_session.scalar(select(model.id).where(model.id == source_id)) == source_id
        )
        assert path.exists()
        if confirmed:
            with patch.dict(draft_executor.EXECUTOR_REGISTRY):
                draft_executor.register_executor(
                    "application_action", execute_application_action_draft
                )
                result = await draft_executor._execute_confirmed_draft(
                    {
                        "draft_id": item.id,
                        "draft_type": "application_action",
                        "draft_content": draft.model_dump(mode="json"),
                    },
                    {"configurable": {"thread_id": "source-delete-flow"}},
                    "source-delete-flow",
                    "fr",
                )
            assert result.success and result.result_data["committed"]
            with pytest.raises(CommandRejected, match="CONFIRMATION_MISSING"):
                await execute_application_action_draft(
                    draft.model_dump(mode="json"), owner, object()
                )
        assert (
            await async_session.scalar(select(model.id).where(model.id == source_id)) is None
        ) == confirmed
        assert (
            await async_session.scalar(select(RAGDocument.id).where(RAGDocument.id == document_id))
            is None
        ) == confirmed
        assert path.exists() is not confirmed
        changes = []
        while not events.empty():
            event = events.get_nowait()
            if event.type == "application_state_changed":
                changes.append(event)
        assert len(changes) == int(confirmed)
        if confirmed:
            assert changes[0].metadata["change"]["resources"] == ["spaces"]
            assert changes[0].metadata["change"]["changed_fields"] == ["source_to_delete"]
