"""Real pair and account fences keep shared timing independent from private work."""

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.focus.lifecycle import NativeFocusLifecycle
from src.domains.focus.models import FocusInterval
from src.domains.focus.schemas import CreateInterval, FocusCommand
from src.domains.focus.service import FocusService
from src.domains.focus.shared_models import FocusMembership
from src.domains.focus.shared_schemas import CreateRhythm, RhythmCommand
from src.domains.focus.sharing import FocusSharing
from src.domains.peers.models import PeerConnection, canonical_pair
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


@pytest.fixture
async def pair(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> tuple[UUID, UUID]:
    monkeypatch.setattr(settings, "focus_enabled", True)
    monkeypatch.setattr(settings, "peers_enabled", True)
    first = await commit_owner(async_engine, committed_user_ids)
    second = await commit_owner(async_engine, committed_user_ids)
    lo, hi = canonical_pair(first, second)
    async with AsyncSession(async_engine) as db:
        db.add(PeerConnection(user_a_id=lo, user_b_id=hi, requested_by_id=first, status="accepted"))
        await db.commit()
    return first, second


async def _prepare(db: AsyncSession, owner: UUID) -> UUID:
    service = FocusService(db)
    grant = await service.grant(owner)
    await service.create(
        owner, CreateInterval(command_id=uuid4(), resource_id=grant.resource_id, grant=grant.grant)
    )
    await db.commit()
    return grant.resource_id


async def _lobby(db: AsyncSession, owner: UUID, interval: UUID) -> UUID:
    service = FocusSharing(db)
    grant = await service.grant(owner)
    await service.create(
        owner,
        CreateRhythm(
            command_id=uuid4(),
            resource_id=grant.resource_id,
            grant=grant.grant,
            interval_id=interval,
            interval_revision=1,
            future_admissions=True,
        ),
    )
    await db.commit()
    return grant.resource_id


async def test_expired_consent_cannot_prevent_a_person_starting_alone(
    async_engine: AsyncEngine, pair: tuple[UUID, UUID]
) -> None:
    owner, _ = pair
    async with AsyncSession(async_engine) as db:
        interval = await _prepare(db, owner)
        rhythm = await _lobby(db, owner, interval)
        membership = await db.scalar(
            select(FocusMembership).where(
                FocusMembership.rhythm_id == rhythm, FocusMembership.user_id == owner
            )
        )
        assert membership is not None
        membership.expires_at -= timedelta(days=1)
        await db.commit()
        result = await FocusService(db).command(
            owner, interval, FocusCommand(command_id=uuid4(), revision=1, action="start")
        )
        await db.commit()
        assert result.revision == 2
        row = await db.get(FocusInterval, interval)
        assert row is not None and row.phase == "active"


async def test_invitation_admission_and_individual_start_are_three_distinct_acts(
    async_engine: AsyncEngine, pair: tuple[UUID, UUID]
) -> None:
    host, guest = pair
    async with AsyncSession(async_engine) as db:
        host_interval, guest_interval = await _prepare(db, host), await _prepare(db, guest)
        rhythm = await _lobby(db, host, host_interval)
        service = FocusSharing(db)
        await service.command(
            host,
            rhythm,
            RhythmCommand(command_id=uuid4(), revision=1, action="invite", peer_id=guest),
        )
        await db.commit()
        preview = await service.read_one(guest, rhythm)
        assert preview is not None and [row.id for row in preview.participants] == [host]
        assert preview.membership == "invited" and preview.deadline_at is None
        await db.commit()
        await service.command(
            guest,
            rhythm,
            RhythmCommand(
                command_id=uuid4(),
                revision=2,
                action="admit",
                interval_id=guest_interval,
                interval_revision=1,
                future_admissions=True,
            ),
        )
        await db.commit()
        guest_row = await db.get(FocusInterval, guest_interval)
        assert guest_row is not None and guest_row.started_at is None
        await db.rollback()
        await service.command(
            host,
            rhythm,
            RhythmCommand(
                command_id=uuid4(), revision=3, action="participate", interval_revision=1
            ),
        )
        await db.commit()
        await service.command(
            guest,
            rhythm,
            RhythmCommand(
                command_id=uuid4(), revision=4, action="participate", interval_revision=1
            ),
        )
        await db.commit()
        rows = (
            await db.scalars(
                select(FocusInterval).where(FocusInterval.id.in_((host_interval, guest_interval)))
            )
        ).all()
        assert len({row.deadline_at for row in rows}) == 1
        assert len({row.started_at for row in rows}) == 2
        deadline = rows[0].deadline_at
        await service.command(
            host, rhythm, RhythmCommand(command_id=uuid4(), revision=5, action="leave")
        )
        await db.commit()
        remaining = await service.read_one(guest, rhythm)
        assert remaining is not None and remaining.admission_closed
        assert [row.id for row in remaining.participants] == [guest]
        assert remaining.deadline_at == deadline
        await db.refresh(rows[0])
        assert rows[0].phase == "active" and rows[0].deadline_at == deadline
        private = FocusService(db)
        await private.command(
            guest, guest_interval, FocusCommand(command_id=uuid4(), revision=2, action="pause")
        )
        await db.commit()
        paused = await db.get(FocusInterval, guest_interval)
        assert paused is not None and paused.phase == "paused"
        await private.command(
            guest, guest_interval, FocusCommand(command_id=uuid4(), revision=3, action="resume")
        )
        await db.commit()
        shared = await service.read_one(guest, rhythm)
        assert shared is not None and shared.deadline_at == deadline
        host_row = await db.get(FocusInterval, host_interval)
        assert host_row is not None and host_row.deadline_at == deadline


async def test_solo_start_refuses_joined_lobby_and_pair_revocation_is_atomic(
    async_engine: AsyncEngine, pair: tuple[UUID, UUID]
) -> None:
    host, guest = pair
    async with AsyncSession(async_engine) as db:
        interval = await _prepare(db, host)
        rhythm = await _lobby(db, host, interval)
        await FocusSharing(db).command(
            host,
            rhythm,
            RhythmCommand(command_id=uuid4(), revision=1, action="invite", peer_id=guest),
        )
        await db.commit()
        with pytest.raises(BaseAPIException) as error:
            await FocusService(db).command(
                host, interval, FocusCommand(command_id=uuid4(), revision=1, action="start")
            )
        detail: object = error.value.detail
        assert detail == {"error_code": "focus_leave_or_participate"}
        await db.rollback()
        await NativeFocusLifecycle().pair(db, host, guest)
        await db.rollback()
        assert await FocusSharing(db).read_one(guest, rhythm) is not None
        await db.commit()
        await NativeFocusLifecycle().pair(db, host, guest)
        await db.commit()
        assert await FocusSharing(db).read_one(guest, rhythm) is None
        row = await db.get(FocusInterval, interval)
        assert row is not None and row.phase == "prepared"
