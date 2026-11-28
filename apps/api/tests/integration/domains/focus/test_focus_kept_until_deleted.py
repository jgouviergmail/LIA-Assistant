"""Real SQL proves a Focus session is kept until its owner deletes it (owner rule 2026-11-18).

Nothing purges a session on a clock any more. What the person deletes must
therefore really go — a deleted row can no longer wait for a deadline that
never comes — and a view must no longer read every session ever made.
"""

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import FOCUS_HISTORY_PAGE_SIZE
from src.core.retention import KEPT_UNTIL_DELETED
from src.domains.focus.attempt_models import FocusAttempt, FocusExecution
from src.domains.focus.attempt_schemas import CoachAnswer, CoachRequest
from src.domains.focus.attempts import FocusAttempts
from src.domains.focus.models import FocusInterval
from src.domains.focus.repository import FocusRepository, database_now, lock_owner
from src.domains.focus.retention import purge_expired_payloads, purge_owner
from src.domains.focus.schemas import CreateInterval, FocusCommand, PrivateContent
from src.domains.focus.service import FocusService
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


@pytest.fixture
async def owner(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> UUID:
    """An account on a deployment that keeps sessions until their owner deletes them."""
    monkeypatch.setattr(settings, "focus_enabled", True)
    monkeypatch.setattr(settings, "focus_coaching_enabled", True)
    monkeypatch.setattr(settings, "focus_resume_seconds", 0)
    return await commit_owner(async_engine, committed_user_ids)


async def _session(engine: AsyncEngine, owner: UUID, *actions: str, title: str = "Work") -> UUID:
    """Create one session and apply the given commands in order."""
    async with AsyncSession(engine) as db:
        service = FocusService(db)
        grant = await service.grant(owner)
        await db.commit()
        await service.create(
            owner,
            CreateInterval(
                command_id=uuid4(),
                resource_id=grant.resource_id,
                grant=grant.grant,
                content=PrivateContent(intention=title),
            ),
        )
        for revision, action in enumerate(actions, start=1):
            await service.command(
                owner,
                grant.resource_id,
                FocusCommand(command_id=uuid4(), revision=revision, action=action),
            )
        await db.commit()
    return grant.resource_id


async def _sweep(engine: AsyncEngine, owner: UUID) -> None:
    """What the retention job does for one account."""
    async with AsyncSession(engine) as db:
        await lock_owner(db, owner, require_active=False)
        await purge_owner(db, owner)
        await purge_expired_payloads(db)
        await db.commit()


async def test_a_finished_session_is_kept_and_no_sweep_removes_it(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    identity = await _session(async_engine, owner, "start", "finish")
    await _sweep(async_engine, owner)

    async with AsyncSession(async_engine) as db:
        row = await db.get(FocusInterval, identity)
        assert row is not None and row.content_encrypted is not None
        assert row.expires_at == KEPT_UNTIL_DELETED and row.resume_seconds == 0
        view = await FocusService(db).view(owner)
        assert [interval.id for interval in view.intervals] == [identity]
        # A client never reads the kept instant: there is simply no deadline.
        assert view.intervals[0].expires_at is None
        assert view.bounds.resume_seconds == 0


async def test_a_preparation_and_a_pause_wait_for_the_person_not_for_a_clock(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    identity = await _session(async_engine, owner, "start", "pause")
    async with AsyncSession(async_engine) as db:
        row = await db.get(FocusInterval, identity)
        assert row is not None and row.paused_at is not None
        # A month goes by: the pause was frozen in the past, nothing was promised an end.
        row.paused_at -= timedelta(days=30)
        row.started_at = row.paused_at - timedelta(seconds=60)
        row.deadline_at = row.paused_at + timedelta(seconds=600)
        await db.commit()
        view = await FocusService(db).view(owner)
        assert view.current is not None and view.current.phase == "paused"
        assert view.current.expires_at is None


async def test_what_the_person_deletes_leaves_at_the_next_sweep(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    kept = await _session(async_engine, owner, "start", "finish", title="Kept")
    gone = await _session(async_engine, owner, "start", "finish", title="Deleted")
    async with AsyncSession(async_engine) as db:
        await FocusService(db).command(
            owner, gone, FocusCommand(command_id=uuid4(), revision=3, action="delete")
        )
        await db.commit()
        row = await db.get(FocusInterval, gone)
        # The words go at once; the row has a deadline again, and it is now.
        assert row is not None and row.content_encrypted is None
        assert row.expires_at <= await database_now(db)

    await _sweep(async_engine, owner)

    async with AsyncSession(async_engine) as db:
        remaining = (
            await db.scalars(select(FocusInterval.id).where(FocusInterval.user_id == owner))
        ).all()
        assert remaining == [kept]


async def test_a_view_reads_only_what_can_still_change(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    """A history that only grows must not be locked whole at every poll."""
    for _ in range(3):
        await _session(async_engine, owner, "start", "finish")
    current = await _session(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        await lock_owner(db, owner)
        rows = await FocusRepository(db).reconcile(owner, await database_now(db))
        assert [row.id for row in rows] == [current]
        view = await FocusService(db).view(owner)
        assert view.current is not None and view.current.id == current
        assert view.history_total == 4


async def test_a_second_session_is_still_refused_while_one_is_open(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    from src.core.exceptions import BaseAPIException

    await _session(async_engine, owner, "start", "finish")
    await _session(async_engine, owner)
    with pytest.raises(BaseAPIException) as error:
        await _session(async_engine, owner)
    assert error.value.status_code == 409


async def _answered(engine: AsyncEngine, owner: UUID, interval: UUID, revision: int) -> UUID:
    """One coaching proposal answered for a finished session."""
    async with AsyncSession(engine) as db:
        attempts = FocusAttempts(db)
        identity, reservation = await attempts.reserve(
            owner,
            interval,
            CoachRequest(
                command_id=uuid4(),
                revision=revision,
                purpose="recap",
                selected_text="Fictional recap",
                consent=True,
            ),
        )
        assert reservation is not None
        await db.commit()
        await attempts.claim_dispatch(reservation)
        assert await attempts.publish(reservation, CoachAnswer(suggestion="One", next_step="Two"))
        await attempts.close(
            reservation, outcome="answered", usage_state="unavailable", decision_available=False
        )
        await db.commit()
    return identity


async def test_a_proposal_is_kept_with_its_session_and_listed_with_its_page(
    async_engine: AsyncEngine, owner: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import AsyncMock

    monkeypatch.setattr("src.domains.system_settings.service.invalidate_setting_cache", AsyncMock())
    old = await _session(async_engine, owner, "start", "finish", title="Old")
    proposal = await _answered(async_engine, owner, old, revision=3)
    try:
        async with AsyncSession(async_engine) as db:
            payload = await db.get(FocusAttempt, proposal)
            assert payload is not None and payload.expires_at == KEPT_UNTIL_DELETED
            view = await FocusService(db).view(owner)
            (listed,) = view.attempts
            # Kept: an answer, and no deadline to read.
            assert listed.id == proposal and listed.answer is not None
            assert listed.expires_at is None

        # A page of newer sessions pushes the old one to the second page.
        for _ in range(FOCUS_HISTORY_PAGE_SIZE):
            await _session(async_engine, owner, "start", "finish")
        async with AsyncSession(async_engine) as db:
            service = FocusService(db)
            assert (await service.view(owner)).attempts == []
            second = await service.view(owner, offset=FOCUS_HISTORY_PAGE_SIZE)
            assert [row.id for row in second.intervals] == [old]
            assert [row.id for row in second.attempts] == [proposal]

        # Deleting the session withdraws its proposal, and the sweep removes the payload.
        async with AsyncSession(async_engine) as db:
            row = await db.get(FocusInterval, old)
            assert row is not None
            await FocusService(db).command(
                owner, old, FocusCommand(command_id=uuid4(), revision=row.revision, action="delete")
            )
            await db.commit()
        await _sweep(async_engine, owner)
        async with AsyncSession(async_engine) as db:
            assert await db.get(FocusAttempt, proposal) is None
    finally:
        from sqlalchemy import delete

        async with AsyncSession(async_engine) as db:
            await db.execute(delete(FocusExecution).where(FocusExecution.user_id == owner))
            await db.commit()


async def test_a_deployment_that_promises_a_deadline_still_keeps_it(
    async_engine: AsyncEngine, owner: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "focus_resume_seconds", 3600)
    identity = await _session(async_engine, owner, "start", "finish")
    async with AsyncSession(async_engine) as db:
        row = await db.get(FocusInterval, identity)
        assert row is not None and row.ended_at is not None
        assert row.expires_at == row.ended_at + timedelta(seconds=3600)
        view = await FocusService(db).view(owner)
        assert view.intervals[0].expires_at == row.expires_at
        assert view.bounds.resume_seconds == 3600
        row.expires_at = row.ended_at - timedelta(seconds=1)
        row.ended_at -= timedelta(hours=2)
        await db.commit()
    await _sweep(async_engine, owner)
    async with AsyncSession(async_engine) as db:
        assert await db.get(FocusInterval, identity) is None


# -- several at once (owner rule 2026-11-18: « une sélection multiple ») ----------------


async def test_a_selection_is_deleted_each_answered_and_a_refusal_writes_nothing(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    from src.domains.focus.bulk import erase_entries
    from src.domains.focus.models import FocusOutcome
    from src.domains.focus.schemas import BulkErase, EraseItem

    first = await _session(async_engine, owner, "start", "finish", title="First")
    changed = await _session(async_engine, owner, "start", "finish", title="Changed elsewhere")
    recap_only = await _session(async_engine, owner, "start", "finish", "save", title="Recap")
    async with AsyncSession(async_engine) as db:
        service = FocusService(db)
        # Its session is erased, its kept recap stays: the history shows the recap alone.
        await service.command(
            owner, recap_only, FocusCommand(command_id=uuid4(), revision=4, action="delete")
        )
        await db.commit()
        outcome = await db.scalar(select(FocusOutcome.id).where(FocusOutcome.user_id == owner))
        assert outcome is not None
        request = BulkErase(
            command_id=uuid4(),
            items=[
                EraseItem(kind="interval", id=first, revision=3),
                EraseItem(kind="interval", id=changed, revision=99),
                EraseItem(kind="outcome", id=outcome),
                EraseItem(kind="outcome", id=uuid4()),
            ],
        )

        report = await erase_entries(db, owner, request)
        await db.commit()

        assert report.deleted == [first, outcome]
        assert {(skip.id, skip.code) for skip in report.skipped} == {
            (changed, "focus_revision_conflict"),
            (request.items[3].id, "focus_unavailable"),
        }
        view = await service.view(owner)
        assert [row.id for row in view.intervals] == [changed] and view.outcomes == []
        # The refused session kept its words: its savepoint wrote nothing.
        row = await db.get(FocusInterval, changed)
        assert row is not None and row.content_encrypted is not None and row.deleted_at is None

        # The same batch sent again replays the session it deleted.
        again = await erase_entries(db, owner, request)
        await db.commit()
        assert first in again.deleted


def test_a_session_is_deleted_at_the_revision_seen_and_a_recap_carries_none() -> None:
    from pydantic import ValidationError

    from src.domains.focus.schemas import EraseItem

    with pytest.raises(ValidationError, match="revision_matches_kind"):
        EraseItem(kind="interval", id=uuid4())
    with pytest.raises(ValidationError, match="revision_matches_kind"):
        EraseItem(kind="outcome", id=uuid4(), revision=1)
