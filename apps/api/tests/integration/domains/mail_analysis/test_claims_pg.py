"""Claiming a row for its analysis, and the sweep's reads, on PostgreSQL (ADR-263).

What must hold, with two actors: a row due is claimed by ONE run, the newest mail first, under
the bound; a row ready, left, waiting for its next attempt or of another mailbox is never
claimed; a claim gone stale is taken over and the run that held it then writes nothing; a
settlement, a failure and a release are each conditioned on the claim; a failure is retried
later, then said failed — or, for a row holding its sort, ready with that sort; a release gives
rows back untouched; rows left past the grace period are purged and no other; and the sweep
finds the people with something to do — a read asked, never made, old, a Gmail push since, mails
the last read left — and says whose read is due, and no one else.
"""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.domains.mail_analysis.models import MailAnalysisItem
from src.domains.mail_analysis.preferences_repository import MailAnalysisPreferencesRepository
from src.domains.mail_analysis.repository import MailAnalysisItemRepository, Settlement
from src.domains.mail_analysis.vocabulary import MailAnalysisStatus, MailNature, MailPriority
from src.domains.push_channels.models import PushChannelProvider, WebhookChannel
from src.infrastructure.database.session import get_db_context
from tests.integration.domains.mail_analysis.rows import (
    GMAIL,
    NOW,
    OUTLOOK,
    analysis_owner,
    analysis_row,
    stored_row,
)

pytestmark = pytest.mark.integration

_STALE = NOW - timedelta(minutes=15)


async def _claim(owner: UUID, *, limit: int = 10, at: Any = NOW) -> tuple[UUID, list[Any]]:
    token = uuid4()
    async with get_db_context() as db:
        rows = await MailAnalysisItemRepository(db).claim_due(
            owner,
            GMAIL,
            token=token,
            now=at,
            stale_before=at - timedelta(minutes=15),
            limit=limit,
        )
    return token, rows


_SETTLED = Settlement(
    status=MailAnalysisStatus.READY,
    nature=MailNature.ACTION,
    priority=MailPriority.URGENT,
    deadline_on=date(2026, 11, 25),
    event_on=None,
    event_was_on=None,
    analysis_encrypted="record",
)


@pytest.mark.asyncio
async def test_a_due_row_is_claimed_once_the_newest_first_under_the_bound(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    for index in range(4):
        await analysis_row(async_engine, owner, f"m{index}", minutes_ago=index + 1)
    await analysis_row(
        async_engine, owner, "brief", minutes_ago=9, status=MailAnalysisStatus.SORTED
    )
    await analysis_row(async_engine, owner, "ready", status=MailAnalysisStatus.READY)
    await analysis_row(async_engine, owner, "left", left_at=NOW)
    await analysis_row(async_engine, owner, "later", next_attempt_at=NOW + timedelta(minutes=5))
    await analysis_row(async_engine, owner, "other", source=OUTLOOK)

    (_, first), (_, second) = await asyncio.gather(_claim(owner, limit=3), _claim(owner, limit=10))

    claimed = [row.message_id for row in first + second]
    assert sorted(claimed) == ["brief", "m0", "m1", "m2", "m3"], "each due row, once"
    assert len(claimed) == len(set(claimed))
    # Whoever holds the newest mail took the newest first, and no run went past its bound.
    holder = first if any(row.message_id == "m0" for row in first) else second
    assert holder[0].message_id == "m0" and len(first) <= 3


@pytest.mark.asyncio
async def test_a_stale_claim_is_taken_over_and_its_run_writes_nothing(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    row_id = await analysis_row(async_engine, owner, "m1")
    stale, _rows = await _claim(owner)
    assert (await _claim(owner))[1] == [], "a live claim is never taken"

    fresh, taken = await _claim(owner, at=NOW + timedelta(minutes=20))

    assert [row.id for row in taken] == [row_id]
    async with get_db_context() as db:
        items = MailAnalysisItemRepository(db)
        assert not await items.settle(row_id, stale, _SETTLED, now=NOW)
        assert not await items.fail(row_id, stale, code="x", now=NOW, retry_at=None)
        assert await items.release([row_id], stale, now=NOW) == 0
    row = await stored_row(async_engine, row_id)
    assert (row.status, row.claim_token, row.attempts) == (MailAnalysisStatus.PENDING, fresh, 0)
    async with get_db_context() as db:
        assert await MailAnalysisItemRepository(db).settle(row_id, fresh, _SETTLED, now=NOW)
    row = await stored_row(async_engine, row_id)
    assert (row.status, row.claim_token, row.nature, row.analysis_encrypted) == (
        MailAnalysisStatus.READY,
        None,
        MailNature.ACTION,
        "record",
    )


@pytest.mark.asyncio
async def test_a_failure_is_retried_later_then_said_failed(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    row_id = await analysis_row(async_engine, owner, "m1")
    retry = NOW + timedelta(minutes=5)

    token, _rows = await _claim(owner)
    async with get_db_context() as db:
        assert await MailAnalysisItemRepository(db).fail(
            row_id, token, code="no_answer", now=NOW, retry_at=retry
        )
    row = await stored_row(async_engine, row_id)
    assert (row.status, row.attempts, row.next_attempt_at, row.error_code, row.claim_token) == (
        MailAnalysisStatus.PENDING,
        1,
        retry,
        "no_answer",
        None,
    )
    assert (await _claim(owner))[1] == [], "not before its next attempt"

    token, _rows = await _claim(owner, at=retry)
    async with get_db_context() as db:
        await MailAnalysisItemRepository(db).fail(
            row_id, token, code="no_answer", now=retry, retry_at=None
        )
    row = await stored_row(async_engine, row_id)
    assert (row.status, row.attempts) == (MailAnalysisStatus.FAILED, 2)


@pytest.mark.asyncio
async def test_a_row_holding_its_sort_is_ready_with_it_once_no_attempt_is_left(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    row_id = await analysis_row(
        async_engine, owner, "m1", status=MailAnalysisStatus.SORTED, analysis_encrypted="sort"
    )

    token, _rows = await _claim(owner)
    async with get_db_context() as db:
        await MailAnalysisItemRepository(db).fail(
            row_id,
            token,
            code="no_answer",
            now=NOW,
            retry_at=None,
            exhausted=MailAnalysisStatus.READY,
        )

    row = await stored_row(async_engine, row_id)
    assert (row.status, row.analysis_encrypted, row.error_code) == (
        MailAnalysisStatus.READY,
        "sort",
        "no_answer",
    )


@pytest.mark.asyncio
async def test_a_release_gives_rows_back_untouched_and_still_due(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    first = await analysis_row(async_engine, owner, "m1", minutes_ago=1)
    second = await analysis_row(async_engine, owner, "m2", minutes_ago=2)
    token, _rows = await _claim(owner)

    async with get_db_context() as db:
        released = await MailAnalysisItemRepository(db).release([first, second], token, now=NOW)

    assert released == 2
    for row_id in (first, second):
        row = await stored_row(async_engine, row_id)
        assert (row.attempts, row.next_attempt_at, row.error_code, row.claim_token) == (
            0,
            None,
            None,
            None,
        )
    async with get_db_context() as db:
        assert await MailAnalysisItemRepository(db).any_due(owner, now=NOW, stale_before=_STALE)


@pytest.mark.asyncio
async def test_rows_left_past_the_grace_period_are_purged_and_no_other(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    old = await analysis_row(async_engine, owner, "old", left_at=NOW - timedelta(days=8))
    recent = await analysis_row(async_engine, owner, "recent", left_at=NOW - timedelta(days=1))
    live = await analysis_row(async_engine, owner, "live")

    async with get_db_context() as db:
        purged = await MailAnalysisItemRepository(db).purge_left(
            owner, before=NOW - timedelta(days=7)
        )

    assert purged == 1
    async with AsyncSession(async_engine) as db:
        kept = set(
            await db.scalars(select(MailAnalysisItem.id).where(MailAnalysisItem.user_id == owner))
        )
    assert kept == {recent, live} and old not in kept


@pytest.mark.asyncio
async def test_nothing_due_is_said_so_before_any_mailbox_is_opened(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    await analysis_row(async_engine, owner, "ready", status=MailAnalysisStatus.READY)
    await analysis_row(async_engine, owner, "left", left_at=NOW)
    await analysis_row(async_engine, owner, "later", next_attempt_at=NOW + timedelta(minutes=5))

    async with get_db_context() as db:
        assert not await MailAnalysisItemRepository(db).any_due(owner, now=NOW, stale_before=_STALE)


@pytest.mark.asyncio
async def test_the_sweep_finds_the_people_with_something_to_do(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    poll_before = NOW - timedelta(minutes=30)
    fresh = NOW - timedelta(minutes=5)
    owners = {
        "never": await analysis_owner(async_engine, committed_user_ids),
        "asked": await analysis_owner(
            async_engine, committed_user_ids, synced_at=fresh, sync_requested_at=NOW
        ),
        "old": await analysis_owner(
            async_engine, committed_user_ids, synced_at=NOW - timedelta(hours=2)
        ),
        "pushed": await analysis_owner(async_engine, committed_user_ids, synced_at=fresh),
        "more": await analysis_owner(
            async_engine, committed_user_ids, synced_at=fresh, more_to_read=True
        ),
        "rows_due": await analysis_owner(async_engine, committed_user_ids, synced_at=fresh),
        "idle": await analysis_owner(async_engine, committed_user_ids, synced_at=fresh),
        "off": await analysis_owner(
            async_engine, committed_user_ids, enabled=False, since_on=None, synced_at=None
        ),
    }
    await analysis_row(async_engine, owners["rows_due"], "m1")
    async with AsyncSession(async_engine) as db:
        for name, at in (("pushed", NOW), ("idle", fresh - timedelta(minutes=1))):
            db.add(
                WebhookChannel(
                    user_id=owners[name],
                    provider=PushChannelProvider.GOOGLE_GMAIL.value,
                    watch_target=f"{owners[name]}@example.test",
                    channel_id=uuid4().hex,
                    token="t",
                    expiration=NOW + timedelta(days=1),
                    last_notification_at=at,
                )
            )
        await db.commit()

    async with get_db_context() as db:
        found = await MailAnalysisPreferencesRepository(db).due_people(
            now=NOW, poll_before=poll_before, stale_before=_STALE, after=None, limit=100
        )

    named = {owner: name for name, owner in owners.items()}
    due = {named[person.user_id]: person.read_due for person in found if person.user_id in named}
    assert due == {
        "never": True,
        "asked": True,
        "old": True,
        "pushed": True,
        "more": True,
        "rows_due": False,
    }


@pytest.mark.asyncio
async def test_a_stopped_analysis_finishes_the_mail_it_holds_and_claims_no_other(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    # Owner, 2026-11-24: an analysis launched can be stopped before its end; it finishes its
    # last task, then stops, in a coherent state.
    owner = await analysis_owner(async_engine, committed_user_ids, synced_at=NOW)
    for index in range(3):
        await analysis_row(async_engine, owner, f"m{index}", minutes_ago=index + 1)
    token, held = await _claim(owner, limit=1)

    async with get_db_context() as db:
        assert await MailAnalysisPreferencesRepository(db).stop(owner, now=NOW)
        assert not await MailAnalysisPreferencesRepository(db).stop(owner, now=NOW)

    # The mail it holds is written whole; nothing else is claimed, nothing is due to analyse.
    async with get_db_context() as db:
        assert await MailAnalysisItemRepository(db).settle(held[0].id, token, _SETTLED, now=NOW)
    _, more = await _claim(owner)
    assert more == []
    async with get_db_context() as db:
        assert not await MailAnalysisItemRepository(db).any_due(owner, now=NOW, stale_before=_STALE)
        found = await MailAnalysisPreferencesRepository(db).due_people(
            now=NOW,
            poll_before=NOW - timedelta(minutes=30),
            stale_before=_STALE,
            after=None,
            limit=100,
        )
    # Still read when a read is due — the panel keeps following the inbox —, never analysed.
    assert owner not in {person.user_id for person in found}
    left = [await stored_row(async_engine, row.id) for row in held]
    assert left[0].status is MailAnalysisStatus.READY

    async with get_db_context() as db:
        assert await MailAnalysisPreferencesRepository(db).resume(owner, now=NOW)
    _, again = await _claim(owner)
    assert len(again) == 2


@pytest.mark.asyncio
async def test_a_stopped_analysis_is_still_read_when_its_read_is_due(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await analysis_owner(
        async_engine,
        committed_user_ids,
        synced_at=NOW,
        sync_requested_at=NOW + timedelta(seconds=1),
    )
    await analysis_row(async_engine, owner, "m1")
    async with get_db_context() as db:
        await MailAnalysisPreferencesRepository(db).stop(owner, now=NOW)
        found = await MailAnalysisPreferencesRepository(db).due_people(
            now=NOW,
            poll_before=NOW - timedelta(minutes=30),
            stale_before=_STALE,
            after=None,
            limit=100,
        )

    assert [(person.user_id, person.read_due) for person in found if person.user_id == owner] == [
        (owner, True)
    ]
