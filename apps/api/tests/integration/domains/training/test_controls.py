"""Free rehearsal controls remain atomic, explicit and independent of model work."""

import asyncio
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.training.controls import TrainingControls
from src.domains.training.models import TrainingAttempt
from src.domains.training.repository import database_now
from src.domains.training.schemas import ControlCommand, CreateAttempt, Preparation
from src.domains.training.service import TrainingService
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def _prepare(engine: AsyncEngine, owner: UUID) -> UUID:
    """Create using the public preparation contract, without model or provider mocks."""
    async with AsyncSession(engine) as db:
        service = TrainingService(db)
        grant = await service.grant(owner)
        await service.create(
            owner,
            CreateAttempt(
                command_id=uuid4(),
                resource_id=grant.resource_id,
                grant=grant.grant,
                preparation=Preparation(title="A rehearsal", goal="Set a boundary"),
            ),
        )
        await db.commit()
        return grant.resource_id


async def test_pause_resume_stop_and_replay_keep_the_creation_deadline(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "theatre_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    identity = await _prepare(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        service = TrainingService(db)
        original = await service.read(owner, identity)
        control = TrainingControls(db)
        revision = original.revision
        for action, expected in (
            ("start", "practising"),
            ("pause", "paused"),
            ("resume", "practising"),
            ("stop", "review"),
        ):
            command = ControlCommand(command_id=uuid4(), revision=revision, action=action)
            result = await control.apply(owner, identity, command)
            await db.commit()
            assert (await control.apply(owner, identity, command)).replayed
            view = await service.read(owner, identity)
            assert view.phase == expected
            assert view.expires_at == original.expires_at
            revision = result.revision
        with pytest.raises(BaseAPIException) as error:
            await control.apply(
                owner,
                identity,
                ControlCommand(command_id=uuid4(), revision=revision, action="resume"),
            )
        assert error.value.status_code == 409


async def test_two_preparations_cannot_start_concurrently(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "theatre_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    identities = [await _prepare(async_engine, owner) for _ in range(2)]

    async def start(identity: UUID) -> int:
        async with AsyncSession(async_engine) as db:
            try:
                await TrainingControls(db).apply(
                    owner, identity, ControlCommand(command_id=uuid4(), revision=1, action="start")
                )
                await db.commit()
                return 200
            except BaseAPIException as error:
                return error.status_code

    assert sorted(await asyncio.gather(*(start(identity) for identity in identities))) == [200, 409]


async def test_stop_remains_available_when_new_acts_are_disabled(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "theatre_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    identity = await _prepare(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        await TrainingControls(db).apply(
            owner, identity, ControlCommand(command_id=uuid4(), revision=1, action="start")
        )
        await db.commit()
        monkeypatch.setattr(settings, "theatre_enabled", False)
        result = await TrainingControls(db).apply(
            owner, identity, ControlCommand(command_id=uuid4(), revision=2, action="stop")
        )
        await db.commit()
        assert result.revision == 3
        assert (await TrainingService(db).read(owner, identity)).phase == "review"


async def test_expired_active_attempt_does_not_block_a_new_free_start(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "theatre_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    stale = await _prepare(async_engine, owner)
    fresh = await _prepare(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        await TrainingControls(db).apply(
            owner, stale, ControlCommand(command_id=uuid4(), revision=1, action="start")
        )
        row = await db.get(TrainingAttempt, stale)
        assert row is not None
        now = await database_now(db)
        row.created_at = now - timedelta(seconds=3)
        row.expires_at = now - timedelta(seconds=1)
        await db.commit()
        await TrainingControls(db).apply(
            owner, fresh, ControlCommand(command_id=uuid4(), revision=1, action="start")
        )
        await db.commit()
        await db.refresh(row)
        assert row.phase == "closed" and row.outcome == "expired"
        assert (await TrainingService(db).read(owner, fresh)).phase == "practising"
