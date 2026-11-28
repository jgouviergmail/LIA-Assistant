"""Real ownership races: revocation erases permission, never unfinished capacity."""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import replace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.training.controls import TrainingControls
from src.domains.training.execution_models import TrainingExecution
from src.domains.training.executions import TrainingExecutions
from src.domains.training.recovery import close_stopped_worker
from src.domains.training.run_schemas import ActorReply, RunRequest
from src.domains.training.schemas import ControlCommand, CreateAttempt, Preparation, RevisionCommand
from src.domains.training.service import TrainingService
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


@pytest.fixture
async def practice(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[tuple[UUID, UUID]]:
    """Start through native free controls; no model is used by this fixture."""
    monkeypatch.setattr(settings, "theatre_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        service = TrainingService(db)
        grant = await service.grant(owner)
        await service.create(
            owner,
            CreateAttempt(
                command_id=uuid4(),
                resource_id=grant.resource_id,
                grant=grant.grant,
                preparation=Preparation(title="Practice", goal="Decline extra work"),
            ),
        )
        await TrainingControls(db).apply(
            owner, grant.resource_id, ControlCommand(command_id=uuid4(), revision=1, action="start")
        )
        await db.commit()
    yield owner, grant.resource_id
    async with AsyncSession(async_engine) as db:
        # Operational records intentionally have no account FK; the fixture owns this account.
        await db.execute(delete(TrainingExecution).where(TrainingExecution.user_id == owner))
        await db.commit()


async def test_same_command_race_reserves_one_producer_and_one_person_message(
    async_engine: AsyncEngine, practice: tuple[UUID, UUID]
) -> None:
    owner, identity = practice
    command = RunRequest(
        command_id=uuid4(), revision=2, purpose="actor", text="I cannot take this on."
    )

    async def reserve() -> bool:
        async with AsyncSession(async_engine) as db:
            result, producer = await TrainingExecutions(db).reserve(owner, identity, command)
            await db.commit()
            assert result.execution_id is not None
            return producer is not None

    assert sorted(await asyncio.gather(reserve(), reserve())) == [False, True]
    async with AsyncSession(async_engine) as db:
        view = await TrainingService(db).read(owner, identity)
        assert len(view.evidence) == 1 and view.evidence[0].text == command.text


async def test_actor_opening_is_once_and_never_invents_a_person_turn(
    async_engine: AsyncEngine, practice: tuple[UUID, UUID]
) -> None:
    owner, identity = practice
    async with AsyncSession(async_engine) as db:
        request = RunRequest(command_id=uuid4(), revision=2, purpose="actor", opening=True)
        with pytest.raises(BaseAPIException):
            await TrainingExecutions(db).reserve(owner, identity, request)
        await db.rollback()
        # A distinct preparation explicitly chooses the actor to open.
        grant = await TrainingService(db).grant(owner)
        await TrainingService(db).create(
            owner,
            CreateAttempt(
                command_id=uuid4(),
                resource_id=grant.resource_id,
                grant=grant.grant,
                preparation=Preparation(
                    title="Actor opens", goal="Answer an objection", opener="actor"
                ),
            ),
        )
        await TrainingControls(db).apply(
            owner, identity, ControlCommand(command_id=uuid4(), revision=2, action="stop")
        )
        await TrainingControls(db).apply(
            owner, grant.resource_id, ControlCommand(command_id=uuid4(), revision=1, action="start")
        )
        await db.commit()
        request = RunRequest(command_id=uuid4(), revision=2, purpose="actor", opening=True)
        result, producer = await TrainingExecutions(db).reserve(owner, grant.resource_id, request)
        assert producer is not None
        await db.commit()
        repeated, duplicate = await TrainingExecutions(db).reserve(
            owner, grant.resource_id, request
        )
        assert repeated.replayed and duplicate is None
        assert repeated.execution_id == result.execution_id
        view = await TrainingService(db).read(owner, grant.resource_id)
        assert view.opening_claimed and view.evidence == []
        with pytest.raises(BaseAPIException):
            await TrainingExecutions(db).reserve(
                owner,
                grant.resource_id,
                RunRequest(
                    command_id=uuid4(),
                    revision=view.revision,
                    purpose="actor",
                    opening=True,
                ),
            )
        await db.rollback()


async def test_pause_revokes_publication_but_only_joined_owner_closes_capacity(
    async_engine: AsyncEngine, practice: tuple[UUID, UUID]
) -> None:
    owner, identity = practice
    async with AsyncSession(async_engine) as db:
        _, producer = await TrainingExecutions(db).reserve(
            owner,
            identity,
            RunRequest(command_id=uuid4(), revision=2, purpose="actor", text="No, thank you."),
        )
        assert producer is not None
        await db.commit()
        await TrainingExecutions(db).dispatch(producer)
        await db.commit()
        await TrainingControls(db).apply(
            owner, identity, ControlCommand(command_id=uuid4(), revision=3, action="pause")
        )
        await db.commit()
        assert not await TrainingExecutions(db).may_continue(producer)
        assert not await TrainingExecutions(db).publish_actor(
            producer, ActorReply(text="Late answer")
        )
        await db.rollback()
        execution = await db.get(TrainingExecution, producer.id, populate_existing=True)
        assert execution is not None and execution.revoked_at is not None
        assert execution.closed_at is None
        await TrainingExecutions(db).close(
            producer, outcome="cancelled", usage_state="unavailable", decision_available=False
        )
        await db.commit()
        await db.refresh(execution)
        assert execution.closed_at is not None
        assert len((await TrainingService(db).read(owner, identity)).evidence) == 1


async def test_erasure_keeps_unknown_execution_and_replay_cannot_resend(
    async_engine: AsyncEngine, practice: tuple[UUID, UUID]
) -> None:
    owner, identity = practice
    command = RunRequest(
        command_id=uuid4(), revision=2, purpose="actor", text="My decision is final."
    )
    async with AsyncSession(async_engine) as db:
        _, producer = await TrainingExecutions(db).reserve(owner, identity, command)
        assert producer is not None
        await db.commit()
        await TrainingExecutions(db).dispatch(producer)
        await db.commit()
        await TrainingService(db).delete(
            owner, identity, RevisionCommand(command_id=uuid4(), revision=3)
        )
        await db.commit()
        replay, second = await TrainingExecutions(db).reserve(owner, identity, command)
        assert replay.replayed and second is None
        execution = await db.get(TrainingExecution, producer.id, populate_existing=True)
        assert execution is not None and execution.closed_at is None
        assert not await TrainingExecutions(db).may_continue(producer)


async def test_dispatch_is_once_and_success_is_published_once(
    async_engine: AsyncEngine, practice: tuple[UUID, UUID]
) -> None:
    owner, identity = practice
    async with AsyncSession(async_engine) as db:
        _, producer = await TrainingExecutions(db).reserve(
            owner,
            identity,
            RunRequest(command_id=uuid4(), revision=2, purpose="actor", text="I need more time."),
        )
        assert producer is not None
        await db.commit()
        context = await TrainingExecutions(db).dispatch(producer)
        assert context.content.evidence[-1].text == "I need more time."
        await db.commit()
        with pytest.raises(BaseAPIException):
            await TrainingExecutions(db).dispatch(producer)
        await db.rollback()
        assert await TrainingExecutions(db).publish_actor(
            producer, ActorReply(text="What can you offer?")
        )
        await db.commit()
        assert not await TrainingExecutions(db).publish_actor(
            producer, ActorReply(text="Duplicate")
        )
        await db.rollback()
        view = await TrainingService(db).read(owner, identity)
        assert [piece.speaker for piece in view.evidence] == ["person", "actor"]
        assert (
            await db.scalar(
                select(TrainingExecution.closed_at).where(TrainingExecution.id == producer.id)
            )
            is None
        )


async def test_wrong_token_cannot_dispatch_close_or_publish(
    async_engine: AsyncEngine, practice: tuple[UUID, UUID]
) -> None:
    owner, identity = practice
    async with AsyncSession(async_engine) as db:
        _, producer = await TrainingExecutions(db).reserve(
            owner,
            identity,
            RunRequest(
                command_id=uuid4(), revision=2, purpose="actor", text="I need a clear answer."
            ),
        )
        assert producer is not None
        await db.commit()
        intruder = replace(producer, token=uuid4())
        with pytest.raises(BaseAPIException):
            await TrainingExecutions(db).dispatch(intruder)
        await db.rollback()
        await TrainingExecutions(db).close(
            intruder, outcome="cancelled", usage_state="not_sent", decision_available=False
        )
        await db.commit()
        row = await db.get(TrainingExecution, producer.id)
        assert row is not None and row.closed_at is None and row.dispatched_at is None


async def test_capability_off_on_cycle_does_not_revive_reserved_permission(
    async_engine: AsyncEngine, practice: tuple[UUID, UUID]
) -> None:
    from starlette.requests import Request

    from src.domains.system_settings.models import SystemSettingKey
    from src.domains.system_settings.service import write_setting

    owner, identity = practice
    async with AsyncSession(async_engine) as db:
        _, producer = await TrainingExecutions(db).reserve(
            owner,
            identity,
            RunRequest(
                command_id=uuid4(), revision=2, purpose="actor", text="Please respect my decision."
            ),
        )
        assert producer is not None
        await db.commit()
        request = Request({"type": "http", "headers": [], "client": ("127.0.0.1", 1234)})
        for enabled in (False, True):
            await write_setting(
                db,
                SystemSettingKey.CAPABILITY_THEATRE_ENABLED,
                enabled,
                action="training_test_capability",
                admin_user_id=owner,
                request=request,
                change_reason="Disposable authority test",
            )
        with pytest.raises(BaseAPIException):
            await TrainingExecutions(db).dispatch(producer)
        await db.rollback()


async def test_attested_stopped_worker_closes_unknown_work_without_a_retry(
    async_engine: AsyncEngine, practice: tuple[UUID, UUID]
) -> None:
    owner, identity = practice
    async with AsyncSession(async_engine) as db:
        _, producer = await TrainingExecutions(db).reserve(
            owner,
            identity,
            RunRequest(
                command_id=uuid4(), revision=2, purpose="actor", text="Let us clarify this."
            ),
        )
        assert producer is not None
        await db.commit()
        await TrainingExecutions(db).dispatch(producer)
        row = await db.get(TrainingExecution, producer.id)
        assert row is not None
        stopped_boot = uuid4()
        row.worker_boot_id = stopped_boot
        await db.commit()
        with pytest.raises(ValueError):
            await close_stopped_worker(db, stopped_boot, uuid4())
        assert await close_stopped_worker(db, stopped_boot, stopped_boot) == 1
        await db.commit()
        await db.refresh(row)
        assert row.outcome == "unknown" and row.usage_state == "unavailable"
        assert row.operator_closed and row.closed_at is not None
        with pytest.raises(BaseAPIException):
            await TrainingExecutions(db).dispatch(producer)
