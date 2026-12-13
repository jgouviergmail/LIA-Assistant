"""The exchange history on real PostgreSQL (ADR-416).

What the archive's one door keeps and what never enters, what survives the discussion
it was said in, and what age alone erases — each proven where the semantics live: a
savepoint, a transaction, a statement PostgreSQL runs.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.constants import EXCHANGE_HISTORY_RETENTION_DAYS_DEFAULT
from src.core.conversation_target import ConversationKind
from src.core.field_names import FIELD_HIDDEN, FIELD_IS_AUTOMATED_SOURCE, FIELD_RUN_ID
from src.domains.conversations import exchange_history
from src.domains.conversations.exchange_history import (
    erase_exchanges,
    exchange_history_state,
    purge_aged_exchanges,
    record_exchange,
    set_exchange_history,
)
from src.domains.conversations.exchange_history_models import ExchangeAuthor, ExchangeRecord
from src.domains.conversations.lifecycle import ConversationLifecycle
from src.domains.conversations.models import Conversation, ConversationMessage
from src.domains.conversations.service import ConversationService
from src.domains.users.models import User
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration

_CARD = (
    '<div class="lia-response"><h2>Weather</h2>'
    "<p>Sunny, <strong>21 °C</strong> this afternoon.</p></div>"
)


async def _account(db: AsyncSession, **columns: object) -> UUID:
    identity = uuid4()
    db.add(
        User(
            id=identity,
            email=f"owner-{identity}@example.test",
            full_name="Fictional account owner",
            is_active=True,
            is_verified=True,
            **columns,
        )
    )
    await db.flush()
    return identity


async def _discussion(db: AsyncSession, owner: UUID, *, annex: bool = False) -> UUID:
    identity = uuid4() if annex else owner
    db.add(
        Conversation(
            id=identity,
            user_id=owner,
            kind=ConversationKind.SECONDARY if annex else ConversationKind.MAIN,
            runtime_id=uuid4(),
            title="Topic",
            message_count=0,
            total_tokens=0,
        )
    )
    await db.flush()
    return identity


async def _archive(
    db: AsyncSession,
    discussion: UUID,
    role: str,
    content: str,
    metadata: dict[str, Any] | None = None,
    **declared: Any,
) -> ConversationMessage:
    return await ConversationService().archive_message(
        conversation_id=discussion,
        role=role,
        content=content,
        metadata=metadata,
        db=db,
        **declared,
    )


async def _kept(db: AsyncSession, owner: UUID) -> list[ExchangeRecord]:
    rows = await db.scalars(
        select(ExchangeRecord)
        .where(ExchangeRecord.user_id == owner)
        .order_by(ExchangeRecord.written_at, ExchangeRecord.author.desc())
        .execution_options(populate_existing=True)
    )
    return list(rows)


async def _count(db: AsyncSession, owner: UUID) -> int:
    return int(
        await db.scalar(
            select(func.count()).select_from(ExchangeRecord).where(ExchangeRecord.user_id == owner)
        )
        or 0
    )


def _held(owner: UUID, written_at: datetime, *, words: str = "Said then") -> ExchangeRecord:
    return ExchangeRecord(
        user_id=owner,
        message_id=uuid4(),
        conversation_id=uuid4(),
        author=ExchangeAuthor.PERSON,
        words=words,
        written_at=written_at,
    )


class TestTheArchiveDoorKeepsWhatWasSaid:
    async def test_both_sides_of_a_turn_are_kept_with_author_instant_and_turn(
        self, async_session: AsyncSession
    ) -> None:
        owner = await _account(async_session)
        discussion = await _discussion(async_session, owner)
        run_id = str(uuid4())

        asked = await _archive(
            async_session, discussion, "user", "When is the next train?", {FIELD_RUN_ID: run_id}
        )
        answered = await _archive(
            async_session, discussion, "assistant", "At **14:05**.", {FIELD_RUN_ID: run_id}
        )
        await async_session.commit()

        kept = {row.message_id: row for row in await _kept(async_session, owner)}
        assert set(kept) == {asked.id, answered.id}
        person, lia = kept[asked.id], kept[answered.id]
        assert (person.author, person.words) == (ExchangeAuthor.PERSON, "When is the next train?")
        assert (lia.author, lia.words) == (ExchangeAuthor.LIA, "At **14:05**.")
        for row, message in ((person, asked), (lia, answered)):
            assert row.user_id == owner
            assert row.conversation_id == discussion
            assert row.run_id == run_id
            assert row.written_at == message.created_at
            assert (row.kind, row.automated) == (None, False)

    async def test_what_the_archive_names_travels_with_the_words(
        self, async_session: AsyncSession
    ) -> None:
        owner = await _account(async_session)
        discussion = await _discussion(async_session, owner)

        replayed = await _archive(
            async_session,
            discussion,
            "user",
            "Summarise my day",
            {FIELD_IS_AUTOMATED_SOURCE: True},
        )
        notified = await _archive(
            async_session, discussion, "assistant", "A new article", {"type": "proactive_interest"}
        )
        await async_session.commit()

        kept = {row.message_id: row for row in await _kept(async_session, owner)}
        assert (kept[replayed.id].automated, kept[replayed.id].kind) == (True, None)
        assert (kept[notified.id].automated, kept[notified.id].kind) == (
            False,
            "proactive_interest",
        )
        assert kept[notified.id].run_id is None

    async def test_an_html_answer_is_kept_as_its_words(self, async_session: AsyncSession) -> None:
        owner = await _account(async_session)
        discussion = await _discussion(async_session, owner)

        answered = await _archive(async_session, discussion, "assistant", _CARD)
        await async_session.commit()

        (row,) = await _kept(async_session, owner)
        assert row.message_id == answered.id
        assert "<" not in row.words
        assert "Weather" in row.words and "21 °C" in row.words
        # The archive keeps the card itself: the history is a copy of its words.
        assert answered.content == _CARD

    async def test_what_is_no_exchange_never_enters(self, async_session: AsyncSession) -> None:
        owner = await _account(async_session)
        discussion = await _discussion(async_session, owner)

        await _archive(async_session, discussion, "user", "A run's brief", {FIELD_HIDDEN: True})
        await _archive(async_session, discussion, "system", "A system line")
        await _archive(async_session, discussion, "assistant", " \n\t ")
        await _archive(
            async_session,
            discussion,
            "assistant",
            "An incident report",
            {"type": "proactive_diagnostics"},
            administration_notice=True,
        )
        await async_session.commit()

        assert await _count(async_session, owner) == 0
        archived = await async_session.scalar(
            select(func.count())
            .select_from(ConversationMessage)
            .where(ConversationMessage.conversation_id == discussion)
        )
        assert archived == 4

    async def test_an_account_whose_history_is_off_keeps_nothing_new(
        self, async_session: AsyncSession
    ) -> None:
        owner = await _account(async_session)
        discussion = await _discussion(async_session, owner)
        await _archive(async_session, discussion, "user", "Kept while it was on")
        await set_exchange_history(async_session, owner, enabled=False, retention_days=None)

        await _archive(async_session, discussion, "user", "Said while it was off")
        await async_session.commit()

        assert [row.words for row in await _kept(async_session, owner)] == ["Kept while it was on"]

    async def test_a_message_is_kept_once(self, async_session: AsyncSession) -> None:
        owner = await _account(async_session)
        discussion = await _discussion(async_session, owner)
        archived = await _archive(async_session, discussion, "user", "Said once")

        await record_exchange(async_session, archived, administration_notice=False)
        await async_session.commit()

        assert await _count(async_session, owner) == 1

    async def test_a_failed_history_write_never_costs_the_archive_its_message(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        owner = await _account(async_session)
        discussion = await _discussion(async_session, owner)
        monkeypatch.setattr(
            exchange_history, "_keep", lambda message, said, words: text("SELECT 1 / 0")
        )

        archived = await _archive(async_session, discussion, "user", "Still archived")
        await async_session.commit()

        # PostgreSQL aborted the statement, the savepoint took the failure alone.
        still_there = await async_session.get(
            ConversationMessage, archived.id, populate_existing=True
        )
        assert still_there is not None and still_there.content == "Still archived"
        assert await _count(async_session, owner) == 0

    async def test_a_card_the_reader_cannot_read_never_costs_the_archive_its_message(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        owner = await _account(async_session)
        discussion = await _discussion(async_session, owner)

        def refuse(content: str) -> str:
            raise ValueError("unreadable markup")

        monkeypatch.setattr(exchange_history, "html_to_markdown", refuse)

        archived = await _archive(async_session, discussion, "assistant", _CARD)
        await async_session.commit()

        still_there = await async_session.get(
            ConversationMessage, archived.id, populate_existing=True
        )
        assert still_there is not None and still_there.content == _CARD
        assert await _count(async_session, owner) == 0

    async def test_a_failed_history_write_undoes_nothing_the_transaction_had_pending(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Only the history's own statement sits behind its savepoint.

        A change the caller made and had not flushed yet must not ride in that
        savepoint: rolled back with it, it would be discarded in silence.
        """
        owner = await _account(async_session)
        discussion = await _discussion(async_session, owner)
        archived = await _archive(async_session, discussion, "user", "Said before the failure")
        row = await async_session.get(Conversation, discussion)
        assert row is not None
        row.title = "Renamed, not flushed yet"
        monkeypatch.setattr(
            exchange_history,
            "_keep",
            lambda message, said, words: select(func.count())
            .select_from(Conversation)
            .where(text("1 / 0 = 1")),
        )

        await record_exchange(async_session, archived, administration_notice=False)
        await async_session.commit()

        title = await async_session.scalar(
            select(Conversation.title)
            .where(Conversation.id == discussion)
            .execution_options(populate_existing=True)
        )
        assert title == "Renamed, not flushed yet"

    async def test_a_rolled_back_archive_keeps_nothing(self, async_session: AsyncSession) -> None:
        owner = await _account(async_session)
        discussion = await _discussion(async_session, owner)
        await async_session.commit()

        await _archive(async_session, discussion, "user", "Never committed")
        await async_session.rollback()

        assert await _count(async_session, owner) == 0


class TestItSurvivesItsDiscussion:
    async def test_a_reset_then_a_delete_leave_what_was_said(
        self, async_engine: AsyncEngine, committed_user_ids: list[UUID]
    ) -> None:
        owner = await commit_owner(async_engine, committed_user_ids)
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            annex = await _discussion(db, owner, annex=True)
            await _archive(db, annex, "user", "What did we decide?", {FIELD_RUN_ID: "run-1"})
            await _archive(db, annex, "assistant", "To leave on Friday.", {FIELD_RUN_ID: "run-1"})
            await db.commit()
            said = [(row.author, row.words) for row in await _kept(db, owner)]
            assert len(said) == 2

            reset = await ConversationLifecycle(db).request_reset(
                owner, annex, operation_id=uuid4(), expected_revision=0
            )
            assert reset.logical_applied
            archived = await db.scalar(
                select(func.count())
                .select_from(ConversationMessage)
                .where(ConversationMessage.conversation_id == annex)
            )
            assert archived == 0
            assert [(row.author, row.words) for row in await _kept(db, owner)] == said

            await _archive(db, annex, "user", "And after the reset?")
            await db.commit()
            await ConversationLifecycle(db).request_delete(
                owner, annex, operation_id=uuid4(), expected_revision=reset.new_revision
            )
            row = await db.get(Conversation, annex, populate_existing=True)
            assert row is not None and row.deleted_at is not None

            kept = await _kept(db, owner)
            assert [entry.words for entry in kept] == [
                "What did we decide?",
                "To leave on Friday.",
                "And after the reset?",
            ]
            # Where it was said is still named, by a discussion that no longer exists.
            assert {entry.conversation_id for entry in kept} == {annex}


class TestAgeAloneErases:
    async def test_each_account_counts_its_own_days(self, async_session: AsyncSession) -> None:
        now = datetime.now(UTC)
        short = await _account(async_session, exchange_history_retention_days=2)
        default = await _account(async_session)
        hour = timedelta(hours=1)
        async_session.add_all(
            [
                _held(short, now - timedelta(days=2) - hour, words="past two days"),
                _held(short, now - timedelta(days=40), words="long past two days"),
                _held(short, now - timedelta(days=2) + hour, words="within two days"),
                _held(default, now - timedelta(days=3), words="three days"),
                _held(
                    default,
                    now - timedelta(days=EXCHANGE_HISTORY_RETENTION_DAYS_DEFAULT) - hour,
                    words="past the default",
                ),
            ]
        )
        await async_session.flush()

        erased = await purge_aged_exchanges(async_session)

        # The exact count each account lost, said per account.
        assert (erased[short], erased[default]) == (2, 1)
        assert [row.words for row in await _kept(async_session, short)] == ["within two days"]
        assert [row.words for row in await _kept(async_session, default)] == ["three days"]

    async def test_a_history_switched_off_still_empties_by_age(
        self, async_session: AsyncSession
    ) -> None:
        now = datetime.now(UTC)
        owner = await _account(
            async_session, exchange_history_enabled=False, exchange_history_retention_days=1
        )
        async_session.add_all(
            [
                _held(owner, now - timedelta(hours=25), words="aged"),
                _held(owner, now - timedelta(hours=23), words="young"),
            ]
        )
        await async_session.flush()

        assert (await purge_aged_exchanges(async_session)).get(owner) == 1
        assert [row.words for row in await _kept(async_session, owner)] == ["young"]

    async def test_a_day_is_twenty_four_elapsed_hours_where_the_clocks_changed(
        self, async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A zone away from UTC, the evening after its clocks skipped an hour (ADR-318).

        Counted as a calendar day in that zone, « one day ago » is 23 elapsed hours: a
        word said 23 h 30 earlier would be erased half an hour too soon.
        """
        after_the_change = datetime(2026, 3, 8, 18, 0, tzinfo=UTC)

        class _Clock(datetime):
            @classmethod
            def now(cls, tz: Any = None) -> _Clock:  # type: ignore[override]
                return cls.fromtimestamp(after_the_change.timestamp(), tz)

        monkeypatch.setattr(exchange_history, "datetime", _Clock)
        await async_session.execute(text("SET LOCAL TIME ZONE 'America/New_York'"))
        owner = await _account(async_session, exchange_history_retention_days=1)
        async_session.add_all(
            [
                _held(owner, after_the_change - timedelta(hours=23, minutes=30), words="23 h 30"),
                _held(owner, after_the_change - timedelta(hours=24, minutes=30), words="24 h 30"),
            ]
        )
        await async_session.flush()

        assert (await purge_aged_exchanges(async_session)).get(owner) == 1
        assert [row.words for row in await _kept(async_session, owner)] == ["23 h 30"]


class TestThePersonDecides:
    async def test_erasing_empties_their_history_and_no_one_else_s(
        self, async_session: AsyncSession
    ) -> None:
        now = datetime.now(UTC)
        owner = await _account(async_session)
        other = await _account(async_session)
        async_session.add_all([_held(owner, now), _held(owner, now), _held(other, now)])
        await async_session.flush()

        assert await erase_exchanges(async_session, owner) == 2
        assert await erase_exchanges(async_session, owner) == 0
        assert (await _count(async_session, owner), await _count(async_session, other)) == (0, 1)

    async def test_the_state_is_the_switch_the_count_and_the_exact_size(
        self, async_session: AsyncSession
    ) -> None:
        now = datetime.now(UTC)
        owner = await _account(async_session)
        other = await _account(async_session)
        async_session.add_all([_held(owner, now), _held(owner, now), _held(other, now)])
        await async_session.flush()

        state = await exchange_history_state(async_session, owner)
        assert (state.enabled, state.retention_days, state.total) == (
            True,
            EXCHANGE_HISTORY_RETENTION_DAYS_DEFAULT,
            2,
        )

        await set_exchange_history(async_session, owner, enabled=False, retention_days=30)
        state = await exchange_history_state(async_session, owner)
        assert (state.enabled, state.retention_days, state.total) == (False, 30, 2)
        untouched = await exchange_history_state(async_session, other)
        assert (untouched.enabled, untouched.retention_days) == (
            True,
            EXCHANGE_HISTORY_RETENTION_DAYS_DEFAULT,
        )

    async def test_one_setting_is_written_without_the_other(
        self, async_session: AsyncSession
    ) -> None:
        owner = await _account(async_session)

        await set_exchange_history(async_session, owner, enabled=None, retention_days=7)
        state = await exchange_history_state(async_session, owner)
        assert (state.enabled, state.retention_days) == (True, 7)

        await set_exchange_history(async_session, owner, enabled=False, retention_days=None)
        state = await exchange_history_state(async_session, owner)
        assert (state.enabled, state.retention_days) == (False, 7)

    @pytest.mark.parametrize("days", [0, -3, 36501])
    async def test_the_database_itself_refuses_a_count_out_of_its_bounds(
        self, async_session: AsyncSession, days: int
    ) -> None:
        owner = await _account(async_session)

        with pytest.raises(IntegrityError):
            await set_exchange_history(async_session, owner, enabled=None, retention_days=days)
