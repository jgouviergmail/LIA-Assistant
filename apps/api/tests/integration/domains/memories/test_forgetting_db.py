"""A passing fact fades by its owner's own count of days, on real PostgreSQL (ADR-415).

One statement decides and writes: a fact that is unpinned, is no directive, and was
not recalled for the number of days ITS account chose leaves the active set and is
marked forgotten. It stays in the trail, where its owner restores it; nothing is
deleted here. The day the screen shows (``fades_at``) and the statement agree.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import MEMORY_PASSING_RETENTION_DAYS_DEFAULT
from src.domains.auth.preference_commands import (
    AssistantPreferencePatch,
    update_assistant_preferences,
)
from src.domains.conversations.exchange_history_models import ExchangeAuthor, ExchangeRecord
from src.domains.memories.forgetting import (
    fades_at,
    fading_days,
    forget_passing_facts,
    list_forgotten,
    restart_passing_counts,
    restore_forgotten,
)
from src.domains.memories.models import Memory
from src.domains.memories.repository import MemoryRepository
from src.domains.users.models import User
from src.infrastructure.scheduler import memory_cleanup

pytestmark = pytest.mark.integration


async def _user(async_session: AsyncSession, **columns: object) -> User:
    user = User(
        email=f"forgetting-{uuid4().hex[:6]}@example.com",
        hashed_password="x",
        is_active=True,
        is_superuser=False,
        full_name="Passing Facts",
        **columns,
    )
    async_session.add(user)
    await async_session.flush()
    return user


def _days_ago(days: int) -> datetime:
    return datetime.now(UTC) - timedelta(days=days)


async def _hold(
    async_session: AsyncSession,
    owner: User,
    content: str,
    *,
    created: int,
    recalled: int | None = None,
    category: str = "event",
    pinned: bool = False,
    **fields: object,
) -> UUID:
    row = Memory(
        user_id=owner.id,
        content=content,
        category=category,
        pinned=pinned,
        created_at=_days_ago(created),
        last_accessed_at=None if recalled is None else _days_ago(recalled),
        **fields,
    )
    async_session.add(row)
    await async_session.flush()
    return row.id


async def _rows(async_session: AsyncSession, owner: User) -> dict[str, Memory]:
    rows = await async_session.scalars(
        select(Memory).where(Memory.user_id == owner.id).execution_options(populate_existing=True)
    )
    return {row.content: row for row in rows}


class TestWhatFades:
    async def test_only_a_passing_fact_past_its_owner_s_count_fades(
        self, async_session: AsyncSession
    ) -> None:
        owner = await _user(async_session)
        assert owner.memory_passing_retention_days == MEMORY_PASSING_RETENTION_DAYS_DEFAULT == 180
        await _hold(async_session, owner, "recalled long ago", created=400, recalled=200)
        await _hold(async_session, owner, "never recalled, old", created=200)
        await _hold(async_session, owner, "recalled lately", created=400, recalled=10)
        await _hold(async_session, owner, "young", created=20)
        await _hold(async_session, owner, "pinned and old", created=900, pinned=True)
        await _hold(async_session, owner, "unpinned directive", created=900, category="procedural")
        await _hold(
            async_session,
            owner,
            "already retired",
            created=900,
            invalidated_at=_days_ago(5),
        )
        await async_session.commit()

        forgotten = await forget_passing_facts(async_session)
        await async_session.commit()

        assert sorted(forgotten) == [(owner.id, "event"), (owner.id, "event")]
        rows = await _rows(async_session, owner)
        assert {content for content, row in rows.items() if row.forgotten} == {
            "recalled long ago",
            "never recalled, old",
        }
        for content in ("recalled long ago", "never recalled, old"):
            assert rows[content].invalidated_at is not None
        for content in ("recalled lately", "young", "pinned and old", "unpinned directive"):
            assert rows[content].invalidated_at is None
        # A row that had already left the active set is not relabelled.
        assert rows["already retired"].forgotten is False

    async def test_each_account_counts_its_own_days(self, async_session: AsyncSession) -> None:
        patient = await _user(async_session, memory_passing_retention_days=365)
        brisk = await _user(async_session, memory_passing_retention_days=30)
        await _hold(async_session, patient, "kept a year", created=200)
        await _hold(async_session, brisk, "kept a month", created=40)
        await _hold(async_session, brisk, "still young", created=20)
        await async_session.commit()

        forgotten = await forget_passing_facts(async_session)
        await async_session.commit()

        assert forgotten == [(brisk.id, "event")]
        assert (await _rows(async_session, patient))["kept a year"].forgotten is False
        assert (await _rows(async_session, brisk))["still young"].forgotten is False

    async def test_nothing_fades_while_its_owner_keeps_memory_off(
        self, async_session: AsyncSession
    ) -> None:
        owner = await _user(async_session, memory_enabled=False)
        await _hold(async_session, owner, "could not be recalled", created=400)
        await async_session.commit()

        assert await forget_passing_facts(async_session) == []

    async def test_no_day_is_announced_to_an_account_whose_memory_is_off(
        self, async_session: AsyncSession
    ) -> None:
        """The screen's reader and the statement agree there too: nothing fades, no day."""
        resting = await _user(async_session, memory_enabled=False)
        counting = await _user(async_session, memory_passing_retention_days=30)
        await _hold(async_session, resting, "could not be recalled", created=400)
        await async_session.commit()

        assert await fading_days(async_session, resting.id) is None
        assert await fading_days(async_session, counting.id) == 30
        (row,) = (await _rows(async_session, resting)).values()
        assert fades_at(row, await fading_days(async_session, resting.id)) is None

    async def test_the_day_shown_and_the_statement_agree(self, async_session: AsyncSession) -> None:
        """An hour either side of the count: the statement counts elapsed hours.

        The day the screen shows is ``fades_at``; the statement must fade exactly the
        facts whose day has passed, whatever zone the database session runs in.
        """
        owner = await _user(async_session, memory_passing_retention_days=100)
        hour = timedelta(hours=1)
        instants = {
            "an hour past, never recalled": (timedelta(days=100) + hour, None),
            "an hour short, never recalled": (timedelta(days=100) - hour, None),
            "an hour past its last recall": (timedelta(days=500), timedelta(days=100) + hour),
            "an hour short of its last recall": (timedelta(days=500), timedelta(days=100) - hour),
        }
        now = datetime.now(UTC)
        for content, (created, recalled) in instants.items():
            async_session.add(
                Memory(
                    user_id=owner.id,
                    content=content,
                    category="event",
                    pinned=False,
                    created_at=now - created,
                    last_accessed_at=None if recalled is None else now - recalled,
                )
            )
        await async_session.commit()
        due = {
            content
            for content, row in (await _rows(async_session, owner)).items()
            if (when := fades_at(row, 100)) is not None and when < now
        }

        await forget_passing_facts(async_session)
        await async_session.commit()

        rows = await _rows(async_session, owner)
        assert {content for content, row in rows.items() if row.forgotten} == due
        assert due == {"an hour past, never recalled", "an hour past its last recall"}

    async def test_switching_memory_back_on_starts_every_count_again(
        self, async_session: AsyncSession
    ) -> None:
        """Nothing could recall a fact while memory was off: its days are not held against it."""
        owner = await _user(async_session, memory_enabled=False)
        other = await _user(async_session)
        await _hold(async_session, owner, "kept through the silence", created=400, recalled=300)
        await _hold(async_session, owner, "pinned", created=400, pinned=True)
        await _hold(async_session, owner, "a directive", created=400, category="procedural")
        await _hold(async_session, owner, "retired", created=400, invalidated_at=_days_ago(5))
        await _hold(async_session, other, "another account's", created=400)
        await async_session.commit()

        owner.memory_enabled = True
        assert await restart_passing_counts(async_session, owner.id) == 1
        await async_session.commit()

        rows = await _rows(async_session, owner)
        restarted = rows["kept through the silence"].last_accessed_at
        assert restarted is not None and datetime.now(UTC) - restarted < timedelta(minutes=1)
        for content in ("pinned", "a directive", "retired"):
            assert rows[content].last_accessed_at is None
        # The other account's old fact fades; this account's does not.
        assert await forget_passing_facts(async_session) == [(other.id, "event")]


class TestTheTrail:
    async def test_a_forgotten_fact_is_listed_newest_first_with_the_exact_total(
        self, async_session: AsyncSession
    ) -> None:
        owner = await _user(async_session)
        other = await _user(async_session)
        for content, days in (("first", 3), ("second", 2), ("third", 1)):
            await _hold(
                async_session,
                owner,
                content,
                created=400,
                invalidated_at=_days_ago(days),
                forgotten=True,
            )
        await _hold(
            async_session, owner, "retired by a correction", created=9, invalidated_at=_days_ago(1)
        )
        await _hold(
            async_session,
            other,
            "another account's",
            created=400,
            invalidated_at=_days_ago(1),
            forgotten=True,
        )
        await async_session.commit()

        page, total = await list_forgotten(async_session, owner.id, limit=2)

        assert [row.content for row in page] == ["third", "second"]
        assert total == 3

    async def test_restoring_brings_a_fact_back_with_a_fresh_count(
        self, async_session: AsyncSession
    ) -> None:
        owner = await _user(async_session)
        identity = await _hold(
            async_session,
            owner,
            "a trip, forgotten",
            created=400,
            invalidated_at=_days_ago(2),
            forgotten=True,
            consolidation_checked_at=_days_ago(300),
        )
        await async_session.commit()

        restored = await restore_forgotten(async_session, owner.id, identity)
        await async_session.commit()

        assert restored is not None
        row = (await _rows(async_session, owner))["a trip, forgotten"]
        assert row.invalidated_at is None and row.forgotten is False
        assert row.last_accessed_at is not None
        assert datetime.now(UTC) - row.last_accessed_at < timedelta(minutes=1)
        # Compared again with what was learned while it was away.
        assert row.consolidation_checked_at is None
        # And the next pass leaves it alone.
        assert await forget_passing_facts(async_session) == []

    @pytest.mark.parametrize("case", ["retired", "active", "another_account", "unknown"])
    async def test_only_a_forgotten_fact_of_the_account_is_restored(
        self, async_session: AsyncSession, case: str
    ) -> None:
        owner = await _user(async_session)
        other = await _user(async_session)
        targets = {
            "retired": await _hold(
                async_session, owner, "retired", created=9, invalidated_at=_days_ago(1)
            ),
            "active": await _hold(async_session, owner, "active", created=9),
            "another_account": await _hold(
                async_session,
                other,
                "theirs",
                created=400,
                invalidated_at=_days_ago(1),
                forgotten=True,
            ),
            "unknown": uuid4(),
        }
        await async_session.commit()

        assert await restore_forgotten(async_session, owner.id, targets[case]) is None

    async def test_the_trail_purge_takes_a_forgotten_fact_past_its_window(
        self, async_session: AsyncSession
    ) -> None:
        owner = await _user(async_session)
        await _hold(
            async_session,
            owner,
            "long forgotten",
            created=900,
            invalidated_at=_days_ago(91),
            forgotten=True,
        )
        await _hold(
            async_session,
            owner,
            "just forgotten",
            created=900,
            invalidated_at=_days_ago(3),
            forgotten=True,
        )
        await async_session.commit()

        assert await MemoryRepository(async_session).delete_invalidated_older_than(90) == 1
        assert set(await _rows(async_session, owner)) == {"just forgotten"}


class TestTheSwitchOfTheAccount:
    @pytest.mark.parametrize(
        ("was_on", "asked", "restarted"),
        [(False, True, True), (True, True, False), (True, False, False), (False, False, False)],
    )
    async def test_only_switching_memory_back_on_restarts_the_counts(
        self, async_session: AsyncSession, was_on: bool, asked: bool, restarted: bool
    ) -> None:
        """Through the one door that writes the switch, for the screen and the assistant."""
        owner = await _user(async_session, memory_enabled=was_on)
        await _hold(async_session, owner, "kept through the silence", created=400, recalled=300)
        await async_session.commit()

        await update_assistant_preferences(
            async_session, owner.id, AssistantPreferencePatch(memory_enabled=asked)
        )

        row = (await _rows(async_session, owner))["kept through the silence"]
        assert row.last_accessed_at is not None
        counted_from_now = datetime.now(UTC) - row.last_accessed_at < timedelta(minutes=1)
        assert counted_from_now is restarted


class TestTheNightlyJob:
    async def test_it_purges_the_trail_then_fades_and_reports_exact_counts(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        owner = await _user(async_session, exchange_history_retention_days=30)
        # What was said: the history empties by its own count of days (ADR-416).
        async_session.add_all(
            [
                ExchangeRecord(
                    user_id=owner.id,
                    message_id=uuid4(),
                    conversation_id=uuid4(),
                    author=ExchangeAuthor.PERSON,
                    words=words,
                    written_at=_days_ago(age),
                )
                for words, age in (("said last season", 31), ("said last week", 7))
            ]
        )
        await _hold(async_session, owner, "a trip", created=400)
        await _hold(async_session, owner, "a passing taste", created=300, category="preference")
        await _hold(async_session, owner, "pinned", created=400, pinned=True)
        await _hold(async_session, owner, "young", created=5)
        await _hold(
            async_session,
            owner,
            "faded long ago",
            created=900,
            invalidated_at=_days_ago(settings.memory_invalidated_retention_days + 1),
            forgotten=True,
        )
        await async_session.commit()

        @asynccontextmanager
        async def session() -> AsyncIterator[AsyncSession]:
            yield async_session
            await async_session.commit()

        monkeypatch.setattr("src.infrastructure.database.session.get_db_context", session)
        monkeypatch.setattr(memory_cleanup, "get_redis_cache", AsyncMock(return_value=None))

        report = await memory_cleanup.cleanup_memories()

        assert report == {
            "forgotten": 2,
            "by_category": {"event": 1, "preference": 1},
            "accounts": 1,
            "trail_purged": 1,
            "exchanges_erased": 1,
            "exchange_accounts": 1,
        }
        said = await async_session.scalars(
            select(ExchangeRecord.words).where(ExchangeRecord.user_id == owner.id)
        )
        assert list(said) == ["said last week"]
        rows = await _rows(async_session, owner)
        # The fact that faded long ago is gone for good; today's are in the trail.
        assert set(rows) == {"a trip", "a passing taste", "pinned", "young"}
        assert {content for content, row in rows.items() if row.forgotten} == {
            "a trip",
            "a passing taste",
        }
