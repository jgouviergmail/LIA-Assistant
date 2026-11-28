"""Native account erasure removes private Focus records without taking a peer's work."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.account_export.models import AccountExportJob
from src.domains.focus.attempt_models import FocusAttempt, FocusExecution
from src.domains.focus.attempt_schemas import CoachRequest
from src.domains.focus.attempts import FocusAttempts
from src.domains.focus.models import FocusInterval, FocusOutcome
from src.domains.focus.schemas import FocusCommand, PrivateContent
from src.domains.focus.service import FocusService
from src.domains.focus.shared_schemas import RhythmCommand
from src.domains.focus.sharing import FocusSharing
from src.domains.users.account_deletion_service import AccountDeletionService
from src.domains.users.models import User
from tests.integration.domains.focus.test_shared_rhythm import (
    _lobby,
    _prepare,
)
from tests.integration.domains.focus.test_shared_rhythm import (
    pair as pair,
)
from tests.integration.test_account_deletion_gdpr import native_cleanup as native_cleanup

pytestmark = pytest.mark.integration


async def _keep_recap(db: AsyncSession, owner: UUID) -> None:
    """Keep a real ended interval through its native command boundary."""
    interval = await _prepare(db, owner)
    for revision, action in enumerate(("start", "finish", "save"), start=1):
        await FocusService(db).command(
            owner,
            interval,
            FocusCommand(
                command_id=uuid4(),
                revision=revision,
                action=action,
                content=PrivateContent(recap="Fictional result") if action == "save" else None,
            ),
        )
        await db.commit()


async def test_account_purge_preserves_peer_timer_recap_and_unjoined_execution_debt(
    async_engine: AsyncEngine, pair: tuple[UUID, UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exercise the actual purge and cleanup adapters, with SQL and Redis fixtures."""
    monkeypatch.setattr(settings, "focus_coaching_enabled", True)
    owner, peer = pair
    async with AsyncSession(async_engine, expire_on_commit=False) as db:
        await _keep_recap(db, owner)
        await _keep_recap(db, peer)
        first, second = await _prepare(db, owner), await _prepare(db, peer)
        rhythm = await _lobby(db, owner, first)
        sharing = FocusSharing(db)
        commands = (
            (owner, RhythmCommand(command_id=uuid4(), revision=1, action="invite", peer_id=peer)),
            (
                peer,
                RhythmCommand(
                    command_id=uuid4(),
                    revision=2,
                    action="admit",
                    interval_id=second,
                    interval_revision=1,
                    future_admissions=True,
                ),
            ),
            (
                owner,
                RhythmCommand(
                    command_id=uuid4(), revision=3, action="participate", interval_revision=1
                ),
            ),
            (
                peer,
                RhythmCommand(
                    command_id=uuid4(), revision=4, action="participate", interval_revision=1
                ),
            ),
        )
        for actor, command in commands:
            await sharing.command(actor, rhythm, command)
            await db.commit()
        peer_deadline = await db.scalar(
            select(FocusInterval.deadline_at).where(FocusInterval.id == second)
        )
        attempt_id, reservation = await FocusAttempts(db).reserve(
            owner,
            first,
            CoachRequest(
                command_id=uuid4(),
                revision=2,
                purpose="help",
                selected_text="Fictional question",
                consent=True,
            ),
        )
        assert reservation is not None
        db.add(
            AccountExportJob(
                user_id=owner, status="done", expires_at=datetime.now(UTC) + timedelta(hours=1)
            )
        )
        user = await db.get(User, owner)
        assert user is not None
        user.is_active = False
        await db.commit()
        deleted, _ = await AccountDeletionService(db).delete_account(owner, admin_user_id=None)
        assert deleted.deleted_at is not None
    async with AsyncSession(async_engine) as db:
        for model in (FocusInterval, FocusOutcome, FocusAttempt, AccountExportJob):
            assert (
                await db.scalar(
                    select(func.count()).select_from(model).where(model.user_id == owner)
                )
                == 0
            )
        debt = await db.get(FocusExecution, attempt_id)
        assert debt is not None and debt.closed_at is None and debt.revoked_at is not None
        peer_interval = await db.get(FocusInterval, second)
        assert peer_interval is not None and peer_interval.phase == "active"
        assert peer_interval.deadline_at == peer_deadline
        assert (
            await db.scalar(
                select(func.count()).select_from(FocusOutcome).where(FocusOutcome.user_id == peer)
            )
            == 1
        )
        shared = await FocusSharing(db).read_one(peer, rhythm)
        assert shared is not None and shared.admission_closed
        assert [participant.id for participant in shared.participants] == [peer]
