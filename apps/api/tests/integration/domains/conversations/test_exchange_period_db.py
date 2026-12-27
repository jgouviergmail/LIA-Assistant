"""A period of the exchange history read in a block, on PostgreSQL (ADR-416 amendment).

The journal's consolidation reads what was said over the last days as ONE block, to
analyse it from a distance. The period, the routine turns left out, the bound and the
cut of a long text are SQL, so they are proven where they run.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.conversations.exchange_history_models import ExchangeAuthor, ExchangeRecord
from src.domains.conversations.exchange_period import read_period, said_since
from src.domains.users.models import User

pytestmark = pytest.mark.integration

_T0 = datetime(2026, 11, 1, 9, 0, tzinfo=UTC)
#: Wide enough for every short test sentence: the cut is told apart where a test is about it.
_WIDE = 500


async def _account(session: AsyncSession, name: str, *, kept: bool = True) -> User:
    user = User(
        email=f"{name}@test.local",
        hashed_password="x",
        is_active=True,
        exchange_history_enabled=kept,
    )
    session.add(user)
    await session.flush()
    return user


def _said(
    session: AsyncSession,
    user: User,
    words: str,
    *,
    minutes: int,
    author: ExchangeAuthor = ExchangeAuthor.PERSON,
    automated: bool = False,
    run_id: str | None = None,
    kind: str | None = None,
    conversation_id: UUID | None = None,
) -> ExchangeRecord:
    record = ExchangeRecord(
        id=uuid4(),
        user_id=user.id,
        message_id=uuid4(),
        conversation_id=conversation_id or uuid4(),
        run_id=run_id,
        author=author,
        kind=kind,
        automated=automated,
        words=words,
        written_at=_T0 + timedelta(minutes=minutes),
    )
    session.add(record)
    return record


async def test_a_period_is_what_was_said_since_an_instant_in_the_order_it_was_said(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session, "period-order")
    talk = uuid4()
    _said(async_session, owner, "before the period", minutes=-5)
    _said(
        async_session, owner, "second", minutes=2, author=ExchangeAuthor.LIA, conversation_id=talk
    )
    _said(async_session, owner, "first", minutes=1, conversation_id=talk)
    _said(async_session, owner, "third", minutes=3)
    await async_session.flush()

    period = await read_period(async_session, owner.id, since=_T0, limit=10, words_max_chars=_WIDE)

    assert period is not None
    assert [item.words for item in period.items] == ["first", "second", "third"]
    assert [item.author for item in period.items] == [
        ExchangeAuthor.PERSON,
        ExchangeAuthor.LIA,
        ExchangeAuthor.PERSON,
    ]
    # Where it was said travels with it: two exchanges of one discussion read as one.
    assert period.items[0].conversation_id == period.items[1].conversation_id == talk
    assert period.items[0].written_at == _T0 + timedelta(minutes=1)
    assert (period.total, period.replayed) == (3, 0)


async def test_a_routine_s_turn_is_left_out_and_counted(async_session: AsyncSession) -> None:
    """An instruction a routine replays is no behaviour of the person's, nor is its answer."""
    owner = await _account(async_session, "period-routine")
    _said(async_session, owner, "Morning brief", minutes=1, automated=True, run_id="run-routine")
    _said(
        async_session,
        owner,
        "Here is your morning brief.",
        minutes=2,
        author=ExchangeAuthor.LIA,
        run_id="run-routine",
    )
    _said(async_session, owner, "Thanks, shorter tomorrow.", minutes=3, run_id="run-typed")
    _said(async_session, owner, "Noted.", minutes=4, author=ExchangeAuthor.LIA, run_id="run-typed")
    # A turn with no run named is the person's own: nothing joins it to a routine.
    _said(async_session, owner, "And one more thing.", minutes=5)
    # An instruction kept with no run named (adopted from an older archive) is a routine's
    # all the same: the mark on the row says it, whatever joins it to an answer.
    _said(async_session, owner, "Evening brief", minutes=6, automated=True)
    await async_session.flush()

    period = await read_period(async_session, owner.id, since=_T0, limit=10, words_max_chars=_WIDE)

    assert period is not None
    assert [item.words for item in period.items] == [
        "Thanks, shorter tomorrow.",
        "Noted.",
        "And one more thing.",
    ]
    assert (period.total, period.replayed) == (3, 3)


async def test_another_account_s_routine_never_leaves_a_turn_out(
    async_session: AsyncSession,
) -> None:
    """Accounts are read apart, down to the runs: one's routine says nothing of another's turn."""
    owner = await _account(async_session, "period-own-runs")
    other = await _account(async_session, "period-their-runs")
    _said(async_session, other, "Their brief", minutes=1, automated=True, run_id="run-shared")
    _said(async_session, owner, "My own words", minutes=2, run_id="run-shared")
    await async_session.flush()

    period = await read_period(async_session, owner.id, since=_T0, limit=10, words_max_chars=_WIDE)

    assert period is not None
    assert [item.words for item in period.items] == ["My own words"]
    assert (period.total, period.replayed) == (1, 0)


async def test_a_period_longer_than_its_bound_keeps_the_newest_and_states_its_exact_size(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session, "period-bound")
    for minute in range(1, 6):
        _said(async_session, owner, f"said {minute}", minutes=minute)
    await async_session.flush()

    period = await read_period(async_session, owner.id, since=_T0, limit=3, words_max_chars=_WIDE)

    assert period is not None
    assert [item.words for item in period.items] == ["said 3", "said 4", "said 5"]
    assert period.total == 5


async def test_a_long_text_is_read_by_its_beginning_and_says_it_was_cut(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session, "period-cut")
    _said(async_session, owner, "long " * 40, minutes=1)
    _said(async_session, owner, "short", minutes=2)
    await async_session.flush()

    period = await read_period(async_session, owner.id, since=_T0, limit=10, words_max_chars=50)

    assert period is not None
    long, short = period.items
    assert (long.words, long.cut) == (("long " * 40)[:50], True)
    assert (short.words, short.cut) == ("short", False)


async def test_what_lia_said_on_its_own_carries_its_kind(async_session: AsyncSession) -> None:
    owner = await _account(async_session, "period-kind")
    _said(
        async_session,
        owner,
        "A thought for your afternoon.",
        minutes=1,
        author=ExchangeAuthor.LIA,
        kind="proactive_heartbeat",
    )
    await async_session.flush()

    period = await read_period(async_session, owner.id, since=_T0, limit=10, words_max_chars=_WIDE)

    assert period is not None
    assert [(item.author, item.kind) for item in period.items] == [
        (ExchangeAuthor.LIA, "proactive_heartbeat")
    ]


async def test_a_history_switched_off_is_not_read(async_session: AsyncSession) -> None:
    """The switch stops what an analysis may read, as it stops a search and a recall."""
    owner = await _account(async_session, "period-off", kept=False)
    _said(async_session, owner, "kept before the switch", minutes=1)
    await async_session.flush()

    assert (
        await read_period(async_session, owner.id, since=_T0, limit=10, words_max_chars=_WIDE)
        is None
    )


async def test_something_was_said_since_an_instant_only_by_what_a_period_would_read(
    async_session: AsyncSession,
) -> None:
    """New matter for an analysis: an exchange it would read, never a routine's turn."""
    owner = await _account(async_session, "period-since")
    assert not await said_since(async_session, owner.id, since=None)

    _said(async_session, owner, "Morning brief", minutes=1, automated=True, run_id="run-routine")
    _said(
        async_session,
        owner,
        "Here is your morning brief.",
        minutes=2,
        author=ExchangeAuthor.LIA,
        run_id="run-routine",
    )
    await async_session.flush()
    # A routine ran: nothing the person said, nothing to step back from.
    assert not await said_since(async_session, owner.id, since=_T0)

    _said(async_session, owner, "Shorter tomorrow.", minutes=3)
    await async_session.flush()
    assert await said_since(async_session, owner.id, since=_T0)
    assert await said_since(async_session, owner.id, since=None)
    # Said before the instant: not new.
    assert not await said_since(async_session, owner.id, since=_T0 + timedelta(minutes=3))


async def test_nothing_is_said_since_for_a_history_switched_off(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session, "period-since-off", kept=False)
    _said(async_session, owner, "kept before the switch", minutes=1)
    await async_session.flush()

    assert not await said_since(async_session, owner.id, since=_T0)


async def test_an_empty_period_and_another_account_s_exchanges(
    async_session: AsyncSession,
) -> None:
    owner = await _account(async_session, "period-own")
    other = await _account(async_session, "period-other")
    _said(async_session, other, "theirs", minutes=1)
    await async_session.flush()

    period = await read_period(async_session, owner.id, since=_T0, limit=10, words_max_chars=_WIDE)

    assert period is not None
    assert (period.items, period.total, period.replayed) == ([], 0, 0)


async def test_exchanges_said_at_one_instant_read_in_the_order_of_their_identifiers(
    async_session: AsyncSession,
) -> None:
    """Every ordering ends on the identifier: two exchanges of one instant keep one order."""
    owner = await _account(async_session, "period-tied")
    first, second = sorted((uuid4(), uuid4()))
    _said(async_session, owner, "Said second", minutes=1).id = second
    _said(async_session, owner, "Said first", minutes=1).id = first
    await async_session.flush()

    period = await read_period(async_session, owner.id, since=_T0, limit=10, words_max_chars=_WIDE)

    assert period is not None
    assert [item.words for item in period.items] == ["Said first", "Said second"]


async def test_a_period_of_routine_turns_alone_reads_nothing_and_still_counts_them(
    async_session: AsyncSession,
) -> None:
    """An empty page keeps its counts: they come with it, from the same statement."""
    owner = await _account(async_session, "period-routines-only")
    _said(async_session, owner, "Morning brief", minutes=1, automated=True, run_id="run-a")
    _said(
        async_session,
        owner,
        "Here is your brief.",
        minutes=2,
        author=ExchangeAuthor.LIA,
        run_id="run-a",
    )
    await async_session.flush()

    period = await read_period(async_session, owner.id, since=_T0, limit=10, words_max_chars=_WIDE)

    assert period is not None
    assert (period.items, period.total, period.replayed) == ([], 0, 2)


async def test_a_period_ends_at_the_instant_its_reader_names(async_session: AsyncSession) -> None:
    """A reader that marks what it read by an instant leaves the rest to its next read.

    The consolidation settles « read up to » at the instant it started: what is said
    while it runs belongs to the next pass, whole — in the page AND in the counts.
    """
    owner = await _account(async_session, "period-until")
    _said(async_session, owner, "said before", minutes=1)
    _said(async_session, owner, "said at the instant", minutes=5)
    _said(async_session, owner, "said while the reader ran", minutes=6)
    await async_session.flush()
    read_at = _T0 + timedelta(minutes=5)

    this_pass = await read_period(
        async_session, owner.id, since=_T0, until=read_at, limit=10, words_max_chars=_WIDE
    )
    next_pass = await read_period(
        async_session, owner.id, since=read_at, limit=10, words_max_chars=_WIDE
    )

    assert this_pass is not None and next_pass is not None
    assert [item.words for item in this_pass.items] == ["said before", "said at the instant"]
    assert (this_pass.total, this_pass.replayed) == (2, 0)
    # No exchange is read twice and none is lost between two passes.
    assert [item.words for item in next_pass.items] == ["said while the reader ran"]


async def test_a_routine_that_runs_after_the_instant_leaves_no_turn_out_before_it(
    async_session: AsyncSession,
) -> None:
    """The runs a period leaves out are the period's own: its bounds bound them too."""
    owner = await _account(async_session, "period-until-routine")
    _said(async_session, owner, "The person's own turn", minutes=1, run_id="run-reused")
    _said(async_session, owner, "Morning brief", minutes=9, automated=True, run_id="run-reused")
    _said(async_session, owner, "Evening brief", minutes=2, automated=True, run_id="run-evening")
    await async_session.flush()

    period = await read_period(
        async_session,
        owner.id,
        since=_T0,
        until=_T0 + timedelta(minutes=5),
        limit=10,
        words_max_chars=_WIDE,
    )

    assert period is not None
    assert [item.words for item in period.items] == ["The person's own turn"]
    assert (period.total, period.replayed) == (1, 1)
