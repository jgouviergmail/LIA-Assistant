"""Only a committed outer transaction may announce News changes to this account's tabs."""

import asyncio
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.domains.news import events
from src.domains.news.events import news_hints_per_pass
from src.infrastructure.async_utils import wait_all_background_tasks

pytestmark = pytest.mark.integration


async def _commit_hint(engine: AsyncEngine, owner: UUID, *, rollback: bool = False) -> None:
    """One transaction of its own that arms ``owner``'s hint, as a pass's step does."""
    async with AsyncSession(engine) as db:
        await db.begin()
        events.arm_news_changed(db, owner)
        await (db.rollback() if rollback else db.commit())


async def test_a_pass_tells_each_account_once_when_it_ends(
    async_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[UUID] = []

    async def publish(owner: UUID) -> None:
        seen.append(owner)

    monkeypatch.setattr(events, "_publish", publish)
    first, second, discarded = uuid4(), uuid4(), uuid4()
    async with news_hints_per_pass():
        # A pass commits article by article, here and in the tasks it starts.
        for _ in range(3):
            await _commit_hint(async_engine, first)
        await asyncio.gather(_commit_hint(async_engine, second), _commit_hint(async_engine, first))
        await _commit_hint(async_engine, discarded, rollback=True)
        await wait_all_background_tasks()
        # Nothing leaves while the pass runs.
        assert seen == []
    await wait_all_background_tasks()
    assert sorted(seen) == sorted([first, second])


async def test_a_pass_that_fails_still_tells_what_it_committed(
    async_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[UUID] = []

    async def publish(owner: UUID) -> None:
        seen.append(owner)

    monkeypatch.setattr(events, "_publish", publish)
    owner = uuid4()
    with pytest.raises(RuntimeError, match="provider down"):
        async with news_hints_per_pass():
            await _commit_hint(async_engine, owner)
            raise RuntimeError("provider down")
    await wait_all_background_tasks()
    assert seen == [owner]


async def test_a_commit_after_the_pass_ended_is_told_at_once(
    async_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[UUID] = []

    async def publish(owner: UUID) -> None:
        seen.append(owner)

    monkeypatch.setattr(events, "_publish", publish)
    late, go = uuid4(), asyncio.Event()

    async def outlives_the_pass() -> None:
        await go.wait()
        await _commit_hint(async_engine, late)

    async with news_hints_per_pass():
        # Started inside: the task carries the pass in its context, after the pass ended too.
        task = asyncio.create_task(outlives_the_pass())
    await wait_all_background_tasks()
    assert seen == []
    go.set()
    await task
    await wait_all_background_tasks()
    # The pass that collected it is over: nobody would ever send it, so it leaves now.
    assert seen == [late]


async def test_nested_rollback_discards_its_hint_and_outer_commit_coalesces(
    async_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[UUID] = []

    async def publish(owner: UUID) -> None:
        seen.append(owner)

    monkeypatch.setattr(events, "_publish", publish)
    first, discarded = uuid4(), uuid4()
    async with AsyncSession(async_engine) as db:
        async with db.begin():
            events.arm_news_changed(db, first)
            events.arm_news_changed(db, first)
            nested = await db.begin_nested()
            events.arm_news_changed(db, discarded)
            await nested.rollback()
            assert seen == []
        await wait_all_background_tasks()
    assert seen == [first]


async def test_inner_commit_is_not_a_publication_and_outer_rollback_discards_it(
    async_engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[UUID] = []

    async def publish(owner: UUID) -> None:
        seen.append(owner)

    monkeypatch.setattr(events, "_publish", publish)
    async with AsyncSession(async_engine) as db:
        await db.begin()
        async with db.begin_nested():
            events.arm_news_changed(db, uuid4())
        await wait_all_background_tasks()
        assert seen == []
        await db.rollback()
    await wait_all_background_tasks()
    assert seen == []
