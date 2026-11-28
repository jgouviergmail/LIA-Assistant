"""Checkpoint retries retain evidence provenance, fixed expiry and erasure authority."""

from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.training.checkpoint_schemas import CheckpointRequest
from src.domains.training.checkpoints import TrainingCheckpoints
from src.domains.training.controls import TrainingControls
from src.domains.training.evidence import ActorReply
from src.domains.training.executions import TrainingExecutions
from src.domains.training.export import training_export_query
from src.domains.training.models import TrainingAttempt, TrainingLineage, TrainingPayload
from src.domains.training.run_schemas import RunRequest
from src.domains.training.schemas import (
    ControlCommand,
    CreateAttempt,
    Preparation,
    RevisionCommand,
    UpdatePreparation,
)
from src.domains.training.service import TrainingService
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def _rehearse(db: AsyncSession, owner: UUID) -> UUID:
    """Acknowledge a written turn through the real admission/publication doors."""
    service = TrainingService(db)
    grant = await service.grant(owner)
    await service.create(
        owner,
        CreateAttempt(
            command_id=uuid4(),
            resource_id=grant.resource_id,
            grant=grant.grant,
            preparation=Preparation(title="Boundary", goal="Decline more work"),
        ),
    )
    await TrainingControls(db).apply(
        owner, grant.resource_id, ControlCommand(command_id=uuid4(), revision=1, action="start")
    )
    _, producer = await TrainingExecutions(db).reserve(
        owner,
        grant.resource_id,
        RunRequest(
            command_id=uuid4(), revision=2, purpose="actor", text="I cannot take more work."
        ),
    )
    assert producer is not None
    await db.commit()
    await TrainingExecutions(db).dispatch(producer)
    assert await TrainingExecutions(db).publish_actor(
        producer, ActorReply(text="Could you reconsider?")
    )
    await TrainingExecutions(db).close(
        producer, outcome="answered", usage_state="unavailable", decision_available=False
    )
    await db.commit()
    view = await service.read(owner, grant.resource_id)
    await TrainingControls(db).apply(
        owner, view.id, ControlCommand(command_id=uuid4(), revision=view.revision, action="stop")
    )
    await db.commit()
    return view.id


async def test_retry_keeps_identity_deadline_and_prefix_during_edit_then_erasure_withdraws_branch(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "theatre_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        identity = await _rehearse(db, owner)
        service = TrainingService(db)
        original = await service.read(owner, identity)
        request = CheckpointRequest(command_id=uuid4(), revision=original.revision, watermark=1)
        result = await TrainingCheckpoints(db).create(owner, identity, request)
        await db.commit()
        assert result.checkpoint_id is not None and result.execution_id is None
        assert (await TrainingCheckpoints(db).create(owner, identity, request)).replayed
        grant = await service.grant(owner)
        retry = CreateAttempt(
            command_id=uuid4(),
            resource_id=grant.resource_id,
            grant=grant.grant,
            preparation=original.preparation,
            checkpoint_id=result.checkpoint_id,
        )
        await service.create(owner, retry)
        await db.commit()
        child = await service.read(owner, grant.resource_id)
        assert child.exercise_id == original.exercise_id
        assert child.parent_attempt_id == original.id
        assert child.expires_at == original.expires_at
        assert child.evidence == original.evidence[:1] and child.inherited_evidence_count == 1
        changed = child.preparation.model_copy(update={"goal": "Keep the refusal short"})
        await service.edit(
            owner, child.id, UpdatePreparation(command_id=uuid4(), revision=1, preparation=changed)
        )
        await db.commit()
        edited = await service.read(owner, child.id)
        assert edited.evidence == child.evidence and edited.preparation == changed
        await service.delete(
            owner, original.id, RevisionCommand(command_id=uuid4(), revision=result.revision)
        )
        await db.commit()
        assert (
            await db.scalar(select(TrainingPayload.id).where(TrainingPayload.id == child.id))
            is None
        )
        with pytest.raises(BaseAPIException) as error:
            await service.read(owner, child.id)
        assert error.value.status_code == 410
        assert (await service.create(owner, retry)).replayed


async def test_checkpoint_refuses_unacknowledged_boundary_and_stranger(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "theatre_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    stranger = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        identity = await _rehearse(db, owner)
        view = await TrainingService(db).read(owner, identity)
        for requester, watermark, status in ((owner, 3, 409), (stranger, 1, 404)):
            with pytest.raises(BaseAPIException) as error:
                await TrainingCheckpoints(db).create(
                    requester,
                    identity,
                    CheckpointRequest(
                        command_id=uuid4(), revision=view.revision, watermark=watermark
                    ),
                )
            assert error.value.status_code == status
            await db.rollback()


async def test_ancestor_withdrawal_rolls_back_then_removes_all_generations_but_keeps_sibling(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "theatre_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        root = await _rehearse(db, owner)
        sibling = await _rehearse(db, owner)
        service = TrainingService(db)
        descendants: list[UUID] = []
        parent = root
        for _ in range(2):
            view = await service.read(owner, parent)
            checkpoint = await TrainingCheckpoints(db).create(
                owner,
                parent,
                CheckpointRequest(command_id=uuid4(), revision=view.revision, watermark=1),
            )
            grant = await service.grant(owner)
            await service.create(
                owner,
                CreateAttempt(
                    command_id=uuid4(),
                    resource_id=grant.resource_id,
                    grant=grant.grant,
                    preparation=view.preparation,
                    checkpoint_id=checkpoint.checkpoint_id,
                ),
            )
            for revision, action in ((1, "start"), (2, "stop")):
                await TrainingControls(db).apply(
                    owner,
                    grant.resource_id,
                    ControlCommand(command_id=uuid4(), revision=revision, action=action),
                )
            await db.commit()
            parent = grant.resource_id
            descendants.append(parent)
        assert set(
            (
                await db.scalars(
                    select(TrainingLineage.ancestor_id).where(
                        TrainingLineage.descendant_id == descendants[-1]
                    )
                )
            ).all()
        ) == {root, descendants[0]}
        current = await service.read(owner, root)
        command = RevisionCommand(command_id=uuid4(), revision=current.revision)
        await service.delete(owner, root, command)
        await db.rollback()
        assert (await service.read(owner, descendants[-1])).evidence
        await service.delete(owner, root, command)
        await db.commit()
        assert (await service.read(owner, sibling)).evidence
        assert (
            await db.scalars(select(TrainingPayload.id).where(TrainingPayload.id.in_(descendants)))
        ).all() == []
        exported = (await db.execute(training_export_query("training_payloads", owner))).all()
        assert {row.id for row in exported} == {sibling}
        assert await db.get(TrainingAttempt, descendants[-1]) is not None


async def test_missing_ancestor_payload_refuses_read_and_export_before_cleanup(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "theatre_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        root = await _rehearse(db, owner)
        service = TrainingService(db)
        view = await service.read(owner, root)
        checkpoint = await TrainingCheckpoints(db).create(
            owner, root, CheckpointRequest(command_id=uuid4(), revision=view.revision, watermark=1)
        )
        grant = await service.grant(owner)
        await service.create(
            owner,
            CreateAttempt(
                command_id=uuid4(),
                resource_id=grant.resource_id,
                grant=grant.grant,
                preparation=view.preparation,
                checkpoint_id=checkpoint.checkpoint_id,
            ),
        )
        payload = await db.get(TrainingPayload, root)
        assert payload is not None
        # Simulate a restore losing a transient parent before its pending cleanup runs.
        await db.delete(payload)
        await db.commit()
        assert await db.get(TrainingPayload, grant.resource_id) is not None
        with pytest.raises(BaseAPIException) as error:
            await service.read(owner, grant.resource_id)
        assert error.value.status_code == 410
        assert (await db.execute(training_export_query("training_payloads", owner))).all() == []
