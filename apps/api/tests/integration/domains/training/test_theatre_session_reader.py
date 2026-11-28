"""What LIA's context reads of Theatre, on a real PostgreSQL: started rehearsals, titles, time.

A preparation never started and a deleted rehearsal are not « rehearsals done »;
the time runs from the start to the person's stop; nothing of the preparation,
the exchange or the review leaves the reader.
"""

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.shared.private_sessions import install_session_reader, read_sessions
from src.domains.training.models import TrainingPayload
from src.domains.training.schemas import CreateAttempt, Preparation, RevisionCommand
from src.domains.training.service import TrainingService
from src.domains.training.session_reader import read_theatre_sessions
from tests.helpers.committed_users import commit_owner
from tests.helpers.interleaved_sql_read import interleaved_read
from tests.integration.domains.training.test_checkpoints import _rehearse

pytestmark = pytest.mark.integration


@pytest.fixture
async def owner(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> UUID:
    monkeypatch.setattr(settings, "theatre_enabled", True)
    monkeypatch.setattr(settings, "training_retention_seconds", 0)
    install_session_reader("theatre", read_theatre_sessions)
    return await commit_owner(async_engine, committed_user_ids)


async def test_started_rehearsals_are_counted_grouped_by_title_with_their_time(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    async with AsyncSession(async_engine) as db:
        await _rehearse(db, owner)
        await _rehearse(db, owner)
        gone = await _rehearse(db, owner)
        view = await TrainingService(db).read(owner, gone)
        await TrainingService(db).delete(
            owner, gone, RevisionCommand(command_id=uuid4(), revision=view.revision)
        )
        service = TrainingService(db)
        grant = await service.grant(owner)
        await service.create(
            owner,
            CreateAttempt(
                command_id=uuid4(),
                resource_id=grant.resource_id,
                grant=grant.grant,
                preparation=Preparation(title="Never started", goal="PRIVATE GOAL WORDS"),
            ),
        )
        await db.commit()

    summary = await read_sessions("theatre", owner, now=datetime.now(UTC))

    assert summary.status == "used" and summary.total == 2
    assert [(group.title, group.count) for group in summary.groups] == [("Boundary", 2)]
    # Stopped by the person: the time from the start to the stop is known.
    assert summary.groups[0].seconds is not None
    assert "Decline more work" not in repr(summary) and "PRIVATE GOAL" not in repr(summary)


async def test_theatre_switched_off_is_said_disabled_never_empty(
    async_engine: AsyncEngine, owner: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with AsyncSession(async_engine) as db:
        await _rehearse(db, owner)
    monkeypatch.setattr(settings, "theatre_enabled", False)

    summary = await read_sessions("theatre", owner, now=datetime.now(UTC))

    assert summary.status == "disabled"


async def test_erasure_between_reads_cannot_separate_the_count_from_its_sessions(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    """An erased payload cannot leave a claimed session total beside an empty page."""
    async with AsyncSession(async_engine) as db:
        identity = await _rehearse(db, owner)
        await db.commit()

    async def erase_words() -> None:
        async with AsyncSession(async_engine) as db:
            await db.execute(delete(TrainingPayload).where(TrainingPayload.id == identity))
            await db.commit()

    async with interleaved_read("training_attempts", erase_words):
        result = await read_theatre_sessions(
            user_id=owner, since=datetime(2000, 1, 1, tzinfo=UTC), limit=10
        )
    assert result is not None
    assert result.total == len(result.items) == 1
    assert result.items[0].title == "Boundary"
    after = await read_theatre_sessions(
        user_id=owner, since=datetime(2000, 1, 1, tzinfo=UTC), limit=10
    )
    assert after is not None and after.total == 0 and not after.items


async def test_a_bounded_page_counts_all_owned_rehearsals_only(
    async_engine: AsyncEngine, owner: UUID, committed_user_ids: list[UUID]
) -> None:
    """A one-item page retains the exact total without another person's rehearsal."""
    peer = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        await _rehearse(db, owner)
        await _rehearse(db, owner)
        await _rehearse(db, peer)
        await db.commit()

    result = await read_theatre_sessions(
        user_id=owner, since=datetime(2000, 1, 1, tzinfo=UTC), limit=1
    )

    assert result is not None and result.total == 2
    assert len(result.items) == 1 and result.items[0].title == "Boundary"
