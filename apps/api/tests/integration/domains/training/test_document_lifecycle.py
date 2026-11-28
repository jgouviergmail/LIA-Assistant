"""Volunteered text inherits native preparation encryption, ownership, removal and erasure."""

from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.training.document_schemas import TrainingDocument
from src.domains.training.models import TrainingPayload
from src.domains.training.schemas import (
    CreateAttempt,
    Preparation,
    RevisionCommand,
    UpdatePreparation,
)
from src.domains.training.service import TrainingService
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def test_documents_are_private_removable_and_deleted_with_original_preparation(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "theatre_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    stranger = await commit_owner(async_engine, committed_user_ids)
    document = TrainingDocument(
        name="negotiation.txt", text="PRIVATE DOCUMENT FACT: delivery on Friday."
    )
    preparation = Preparation(title="Negotiate", goal="Agree a date", documents=[document])
    async with AsyncSession(async_engine) as db:
        service = TrainingService(db)
        grant = await service.grant(owner)
        await service.create(
            owner,
            CreateAttempt(
                command_id=uuid4(),
                resource_id=grant.resource_id,
                grant=grant.grant,
                preparation=preparation,
            ),
        )
        await db.commit()
        view = await service.read(owner, grant.resource_id)
        assert view.preparation.documents == [document]
        payload = await db.get(TrainingPayload, grant.resource_id)
        assert payload is not None and document.text not in payload.content_encrypted
        original_deadline = view.expires_at
        await db.commit()
    async with AsyncSession(async_engine) as db:
        with pytest.raises(BaseAPIException):
            await TrainingService(db).read(stranger, grant.resource_id)
    async with AsyncSession(async_engine) as db:
        service = TrainingService(db)
        await service.edit(
            owner,
            grant.resource_id,
            UpdatePreparation(
                command_id=uuid4(),
                revision=1,
                preparation=preparation.model_copy(update={"documents": []}),
            ),
        )
        await db.commit()
        view = await service.read(owner, grant.resource_id)
        assert view.preparation.documents == []
        assert view.expires_at == original_deadline
        await service.delete(
            owner, grant.resource_id, RevisionCommand(command_id=uuid4(), revision=view.revision)
        )
        await db.commit()
        assert await db.get(TrainingPayload, grant.resource_id) is None
