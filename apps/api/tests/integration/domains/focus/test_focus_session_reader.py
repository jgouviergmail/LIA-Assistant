"""What LIA's context reads of Focus, on a real PostgreSQL: started sessions, their titles, their time.

A preparation never started, a discarded session and an erased one are not
« sessions done »; two sessions under one title are one group; a switched-off
Focus is said switched off, never read as « nothing lately ».
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import PRIVATE_SESSIONS_WINDOW_DAYS
from src.domains.focus.models import FocusInterval
from src.domains.focus.schemas import CreateInterval, FocusCommand, PrivateContent
from src.domains.focus.service import FocusService
from src.domains.focus.session_reader import read_focus_sessions
from src.domains.shared.private_sessions import install_session_reader, read_sessions
from tests.helpers.committed_users import commit_owner
from tests.helpers.interleaved_sql_read import interleaved_read

pytestmark = pytest.mark.integration


@pytest.fixture
async def owner(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> UUID:
    monkeypatch.setattr(settings, "focus_enabled", True)
    monkeypatch.setattr(settings, "focus_resume_seconds", 0)
    install_session_reader("focus", read_focus_sessions)
    return await commit_owner(async_engine, committed_user_ids)


async def _session(engine: AsyncEngine, owner: UUID, title: str, *actions: str) -> UUID:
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
                content=PrivateContent(intention=title, recap="PRIVATE RECAP WORDS"),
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


async def test_started_sessions_are_counted_grouped_by_title_and_nothing_else_leaves(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    await _session(async_engine, owner, "Write the report", "start", "finish")
    await _session(async_engine, owner, "write the  REPORT", "start", "finish")
    erased = await _session(async_engine, owner, "Erased work", "start", "finish")
    await _session(async_engine, owner, "Inbox", "start", "finish")
    await _session(async_engine, owner, "Thrown away", "start", "discard")
    async with AsyncSession(async_engine) as db:
        await FocusService(db).command(
            owner, erased, FocusCommand(command_id=uuid4(), revision=3, action="delete")
        )
        await db.commit()
    await _session(async_engine, owner, "Never started")

    summary = await read_sessions("focus", owner, now=datetime.now(UTC))

    assert summary.status == "used" and summary.total == 3
    assert [(group.title, group.count) for group in summary.groups] == [
        ("Inbox", 1),
        ("write the REPORT", 2),
    ]
    assert summary.seconds is not None and summary.seconds >= 0
    # The boundary is the types: nothing but a title, an instant and seconds was read.
    assert "PRIVATE RECAP WORDS" not in repr(summary)


async def test_a_session_older_than_the_week_is_not_this_week(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    old = await _session(async_engine, owner, "Last month", "start", "finish")
    async with AsyncSession(async_engine) as db:
        row = await db.get(FocusInterval, old)
        assert row is not None and row.started_at is not None
        row.started_at -= timedelta(days=PRIVATE_SESSIONS_WINDOW_DAYS + 1)
        await db.commit()

    summary = await read_sessions("focus", owner, now=datetime.now(UTC))

    assert summary.status == "empty" and summary.total == 0


async def test_focus_switched_off_is_said_disabled_never_empty(
    async_engine: AsyncEngine, owner: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _session(async_engine, owner, "Write the report", "start", "finish")
    monkeypatch.setattr(settings, "focus_enabled", False)

    summary = await read_sessions("focus", owner, now=datetime.now(UTC))

    assert summary.status == "disabled"


async def test_erasure_between_reads_cannot_separate_the_count_from_its_sessions(
    async_engine: AsyncEngine, owner: UUID
) -> None:
    """The first read remains coherent when another connection erases the words."""
    identity = await _session(async_engine, owner, "One session", "start", "finish")

    async def erase_words() -> None:
        async with AsyncSession(async_engine) as db:
            await db.execute(
                update(FocusInterval)
                .where(FocusInterval.id == identity)
                .values(content_encrypted=None)
            )
            await db.commit()

    async with interleaved_read("focus_intervals", erase_words):
        result = await read_focus_sessions(
            user_id=owner, since=datetime(2000, 1, 1, tzinfo=UTC), limit=10
        )
    assert result is not None
    assert result.total == len(result.items) == 1
    assert result.items[0].title == "One session"
    after = await read_focus_sessions(
        user_id=owner, since=datetime(2000, 1, 1, tzinfo=UTC), limit=10
    )
    assert after is not None and after.total == 0 and not after.items


async def test_a_bounded_page_counts_all_owned_sessions_only(
    async_engine: AsyncEngine, owner: UUID, committed_user_ids: list[UUID]
) -> None:
    """A one-item page retains the exact total without another person's session."""
    peer = await commit_owner(async_engine, committed_user_ids)
    await _session(async_engine, owner, "Earlier", "start", "finish")
    await _session(async_engine, owner, "Latest", "start", "finish")
    await _session(async_engine, peer, "Someone else's words", "start", "finish")

    result = await read_focus_sessions(
        user_id=owner, since=datetime(2000, 1, 1, tzinfo=UTC), limit=1
    )

    assert result is not None and result.total == 2
    assert [item.title for item in result.items] == ["Latest"]
