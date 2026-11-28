"""Real SQL proves a rehearsal is kept until its owner deletes it (owner rule 2026-11-18).

Nothing purges a rehearsal on a clock any more, so what the person deletes must
really go: the retries built on a deleted rehearsal lose their words with it and
can no longer wait for a deadline that never comes.
"""

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.retention import KEPT_UNTIL_DELETED
from src.domains.training.checkpoint_schemas import CheckpointRequest
from src.domains.training.checkpoints import TrainingCheckpoints
from src.domains.training.controls import TrainingControls
from src.domains.training.models import TrainingAttempt, TrainingCheckpoint, TrainingPayload
from src.domains.training.repository import lock_owner
from src.domains.training.retention import purge_owner
from src.domains.training.schemas import (
    ControlCommand,
    CreateAttempt,
    Preparation,
    RevisionCommand,
)
from src.domains.training.service import TrainingService
from src.domains.training.types import TrainingFeature
from src.domains.training.workspace import read_workspace
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.training.test_checkpoints import _rehearse

pytestmark = pytest.mark.integration


@pytest.fixture
async def owner(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> UUID:
    """An account on a deployment that keeps rehearsals until their owner deletes them."""
    monkeypatch.setattr(settings, "theatre_enabled", True)
    monkeypatch.setattr(settings, "training_retention_seconds", 0)
    return await commit_owner(async_engine, committed_user_ids)


async def _sweep(db: AsyncSession, owner: UUID) -> None:
    """What the retention job does for one account."""
    await purge_owner(db, owner, await lock_owner(db, owner, require_active=False))
    await db.commit()


async def test_a_rehearsal_is_kept_and_no_sweep_removes_it(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    async with AsyncSession(async_engine) as db:
        identity = await _rehearse(db, owner)
        await _sweep(db, owner)

        row = await db.get(TrainingAttempt, identity)
        assert row is not None and row.expires_at == KEPT_UNTIL_DELETED
        assert await db.get(TrainingPayload, identity) is not None
        # A client never reads the kept instant: there is simply no deadline.
        assert (await TrainingService(db).read(owner, identity)).expires_at is None
        await db.rollback()
        workspace = await read_workspace(db, owner, TrainingFeature.THEATRE, 0)
        assert workspace.bounds.retention_seconds == 0
        (entry,) = workspace.history
        assert entry.id == identity and entry.kind != "saved" and entry.expires_at is None


async def test_a_rehearsal_left_open_waits_for_the_person_not_for_a_clock(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    async with AsyncSession(async_engine) as db:
        service = TrainingService(db)
        grant = await service.grant(owner)
        await service.create(
            owner,
            CreateAttempt(
                command_id=uuid4(),
                resource_id=grant.resource_id,
                grant=grant.grant,
                preparation=Preparation(title="Open", goal="Say no"),
            ),
        )
        await TrainingControls(db).apply(
            owner, grant.resource_id, ControlCommand(command_id=uuid4(), revision=1, action="start")
        )
        await db.commit()
        # A month goes by.
        await db.execute(
            update(TrainingAttempt)
            .where(TrainingAttempt.id == grant.resource_id)
            .values(
                created_at=func.clock_timestamp() - timedelta(days=30),
                started_at=func.clock_timestamp() - timedelta(days=30),
            )
        )
        await db.commit()
        await _sweep(db, owner)
        workspace = await read_workspace(db, owner, TrainingFeature.THEATRE, 0)
        assert workspace.active_attempt_id == grant.resource_id
        await db.rollback()
        # ... and the person can still stop it.
        await TrainingControls(db).apply(
            owner, grant.resource_id, ControlCommand(command_id=uuid4(), revision=2, action="stop")
        )
        await db.commit()
        row = await db.get(TrainingAttempt, grant.resource_id)
        assert row is not None and row.phase == "review"


async def test_deleting_a_rehearsal_removes_the_retries_built_on_it(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    async with AsyncSession(async_engine) as db:
        parent = await _rehearse(db, owner)
        service = TrainingService(db)
        original = await service.read(owner, parent)
        result = await TrainingCheckpoints(db).create(
            owner,
            parent,
            CheckpointRequest(command_id=uuid4(), revision=original.revision, watermark=1),
        )
        await db.commit()
        checkpoint = await db.get(TrainingCheckpoint, result.checkpoint_id)
        assert checkpoint is not None and checkpoint.expires_at == KEPT_UNTIL_DELETED
        grant = await service.grant(owner)
        await service.create(
            owner,
            CreateAttempt(
                command_id=uuid4(),
                resource_id=grant.resource_id,
                grant=grant.grant,
                preparation=original.preparation,
                checkpoint_id=result.checkpoint_id,
            ),
        )
        await db.commit()
        retry = await db.get(TrainingAttempt, grant.resource_id)
        # A retry of a kept rehearsal is kept like it.
        assert retry is not None and retry.expires_at == KEPT_UNTIL_DELETED

        await service.delete(
            owner, parent, RevisionCommand(command_id=uuid4(), revision=result.revision)
        )
        await db.commit()
        await db.refresh(retry)
        # Its inherited words went with the rehearsal: it has a deadline again, and it is now.
        assert await db.get(TrainingPayload, retry.id) is None
        assert retry.expires_at <= (await db.execute(select(func.clock_timestamp()))).scalar_one()

        await _sweep(db, owner)
        remaining = (
            await db.scalars(select(TrainingAttempt.id).where(TrainingAttempt.user_id == owner))
        ).all()
        assert remaining == []


async def test_a_deployment_that_promises_a_deadline_still_keeps_it(
    async_engine: AsyncEngine, owner: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "training_retention_seconds", 3600)
    async with AsyncSession(async_engine) as db:
        identity = await _rehearse(db, owner)
        row = await db.get(TrainingAttempt, identity)
        assert row is not None
        assert row.expires_at == row.created_at + timedelta(seconds=3600)
        assert (await TrainingService(db).read(owner, identity)).expires_at == row.expires_at
        await db.rollback()
        await db.execute(
            update(TrainingAttempt)
            .where(TrainingAttempt.id == identity)
            .values(
                created_at=func.clock_timestamp() - timedelta(days=2),
                expires_at=func.clock_timestamp() - timedelta(days=1),
            )
        )
        await db.commit()
        await _sweep(db, owner)
        assert await db.get(TrainingAttempt, identity) is None


# -- several at once (owner rule 2026-11-18: « une sélection multiple ») ----------------


async def test_a_selection_is_deleted_each_answered_and_a_refusal_writes_nothing(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    from src.domains.training.bulk import erase_entries
    from src.domains.training.models import TrainingSavedOutcome
    from src.domains.training.saved import TrainingSaved
    from src.domains.training.schemas import BulkErase, EraseItem
    from tests.integration.domains.training.test_saved_outcomes import _review, _selection

    reviewed = await _review(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        kept = await TrainingSaved(db).save(owner, reviewed.id, _selection(reviewed))
        await db.commit()
        parent = await _rehearse(db, owner)
        service = TrainingService(db)
        original = await service.read(owner, parent)
        result = await TrainingCheckpoints(db).create(
            owner,
            parent,
            CheckpointRequest(command_id=uuid4(), revision=original.revision, watermark=1),
        )
        grant = await service.grant(owner)
        await service.create(
            owner,
            CreateAttempt(
                command_id=uuid4(),
                resource_id=grant.resource_id,
                grant=grant.grant,
                preparation=original.preparation,
                checkpoint_id=result.checkpoint_id,
            ),
        )
        await db.commit()
        retry = await db.get(TrainingAttempt, grant.resource_id)
        stale = await db.get(TrainingAttempt, reviewed.id)
        assert retry is not None and stale is not None
        # Read before the commits below expire the objects.
        retry_id, stale_id = retry.id, stale.id
        request = BulkErase(
            command_id=uuid4(),
            items=[
                # The parent is named BEFORE its retry: the batch still deletes both.
                EraseItem(kind="attempt", id=parent, revision=result.revision),
                EraseItem(kind="attempt", id=retry.id, revision=retry.revision),
                EraseItem(kind="attempt", id=stale.id, revision=stale.revision + 5),
                EraseItem(kind="saved", id=kept.resource_id, revision=kept.revision),
                EraseItem(kind="saved", id=uuid4(), revision=1),
            ],
        )

        report = await erase_entries(db, owner, request)
        await db.commit()

        assert set(report.deleted) == {parent, retry_id, kept.resource_id}
        assert {(skip.id, skip.code) for skip in report.skipped} == {
            (stale_id, "training_revision_conflict"),
            # The saved selections' reader names no code: a bare 404 is « not found ».
            (request.items[4].id, "not_found"),
        }
        # The refused rehearsal kept its words: its savepoint wrote nothing.
        assert await db.get(TrainingPayload, stale_id) is not None
        assert await db.get(TrainingSavedOutcome, kept.resource_id) is None

        # The same batch sent again replays what it deleted, never reports it missing.
        again = await erase_entries(db, owner, request)
        await db.commit()
        assert {parent, retry_id} <= set(again.deleted)
