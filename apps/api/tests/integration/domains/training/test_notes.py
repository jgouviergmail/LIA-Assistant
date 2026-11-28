"""Personal review notes are free, revisioned and subject to the original retention."""

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.training.controls import TrainingControls
from src.domains.training.execution_models import TrainingExecution
from src.domains.training.models import TrainingAttempt
from src.domains.training.notes import TrainingNotes
from src.domains.training.policy import Action
from src.domains.training.repository import database_now
from src.domains.training.schemas import ControlCommand, CreateAttempt, Preparation, UpdateNotes
from src.domains.training.service import TrainingService
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def test_notes_replay_stale_owner_disabled_and_expired(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A review stores only the owner's notes; no model work or sliding deadline."""
    monkeypatch.setattr(settings, "theatre_enabled", True)
    # This test is about a deadline: the deployment promises one (0, the default, keeps
    # a rehearsal until its owner deletes it — see test_training_kept_until_deleted.py).
    monkeypatch.setattr(settings, "training_retention_seconds", 3600)
    owner = await commit_owner(async_engine, committed_user_ids)
    stranger = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        service = TrainingService(db)
        grant = await service.grant(owner)
        await service.create(
            owner,
            CreateAttempt(
                command_id=uuid4(),
                resource_id=grant.resource_id,
                grant=grant.grant,
                preparation=Preparation(title="Boundary", goal="State a limit"),
            ),
        )
        row = await db.get(TrainingAttempt, grant.resource_id)
        assert row is not None
        request = UpdateNotes(
            command_id=uuid4(), revision=row.revision, notes="Keep my request short."
        )
        with pytest.raises(BaseAPIException):
            await TrainingNotes(db).write(owner, row.id, request)
        actions: tuple[Action, ...] = ("start", "stop")
        for action in actions:
            await TrainingControls(db).apply(
                owner,
                row.id,
                ControlCommand(command_id=uuid4(), revision=row.revision, action=action),
            )
        request = request.model_copy(update={"revision": row.revision})
        await db.commit()
        deadline = row.expires_at
        monkeypatch.setattr(settings, "theatre_enabled", False)
        result = await TrainingNotes(db).write(owner, row.id, request)
        await db.commit()
        replay = await TrainingNotes(db).write(owner, row.id, request)
        assert replay.replayed and replay.revision == result.revision
        view = await service.read(owner, row.id)
        assert view.notes == request.notes and view.expires_at == deadline
        with pytest.raises(BaseAPIException):
            await TrainingNotes(db).write(
                owner, row.id, request.model_copy(update={"command_id": uuid4()})
            )
        with pytest.raises(BaseAPIException):
            await TrainingNotes(db).write(
                stranger, row.id, request.model_copy(update={"command_id": uuid4()})
            )
        assert (
            await db.scalar(
                select(func.count())
                .select_from(TrainingExecution)
                .where(TrainingExecution.user_id == owner)
            )
            == 0
        )
        now = await database_now(db)
        row.created_at = now - timedelta(seconds=3)
        row.expires_at = now - timedelta(seconds=1)
        await db.commit()
        with pytest.raises(BaseAPIException):
            await TrainingNotes(db).write(
                owner,
                row.id,
                UpdateNotes(command_id=uuid4(), revision=row.revision, notes="Too late"),
            )
