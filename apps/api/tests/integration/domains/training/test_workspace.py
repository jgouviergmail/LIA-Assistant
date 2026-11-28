"""Exact private history pages, retained reads and no automatic paid work."""

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.training.execution_models import TrainingExecution
from src.domains.training.history import history_page
from src.domains.training.models import TrainingAttempt
from src.domains.training.repository import database_now
from src.domains.training.schemas import CreateAttempt, Preparation
from src.domains.training.service import TrainingService
from src.domains.training.types import TrainingFeature
from src.domains.training.workspace import read_workspace
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def test_history_count_pages_owner_expiry_and_disabled_retained_read(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "theatre_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    stranger = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        service = TrainingService(db)
        identities: list[UUID] = []
        for _ in range(3):
            grant = await service.grant(owner)
            await service.create(
                owner,
                CreateAttempt(
                    command_id=uuid4(),
                    resource_id=grant.resource_id,
                    grant=grant.grant,
                    preparation=Preparation(title="Same title", goal="An explicit practice goal"),
                ),
            )
            identities.append(grant.resource_id)
        await db.commit()
        first, total = await history_page(db, owner, TrainingFeature.THEATRE, 0, 2)
        second, same_total = await history_page(db, owner, TrainingFeature.THEATRE, 2, 2)
        assert total == same_total == 3 and len(first) == 2 and len(second) == 1
        assert {item.id for item in first + second} == set(identities)
        assert len({item.exercise_id for item in first + second}) == 3
        assert await history_page(db, owner, TrainingFeature.THEATRE, 4, 2) == ([], 3)
        assert await history_page(db, stranger, TrainingFeature.THEATRE, 0, 2) == ([], 0)
        row = await db.get(TrainingAttempt, identities[0])
        assert row is not None
        now = await database_now(db)
        row.created_at = now - timedelta(seconds=3)
        row.expires_at = now - timedelta(seconds=1)
        await db.commit()
        monkeypatch.setattr(settings, "theatre_enabled", False)
        view = await read_workspace(db, owner, TrainingFeature.THEATRE, 0)
        assert not view.can_create and not view.actor.available and not view.feedback.available
        assert view.history_total == 2 and len(view.history) == 2
        assert view.active_attempt_id is None and view.unfinished_run is None
        assert (
            await db.scalar(
                select(func.count())
                .select_from(TrainingExecution)
                .where(TrainingExecution.user_id == owner)
            )
            == 0
        )
