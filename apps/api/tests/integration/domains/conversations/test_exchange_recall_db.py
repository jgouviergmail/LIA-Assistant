"""What the exchange history gives back to a turn, on real pgvector (ADR-417).

A turn already computes one vector for the person's message. Kept beside their words,
it lets a later turn find again the exchanges that resemble what the person now says:
the ranking, the switch, what the model already reads and what is never recalled are
SQL predicates beside a cosine distance, so they are proven where they run.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import EXCHANGE_HISTORY_VECTOR_DIMENSIONS
from src.core.conversation_target import ConversationKind
from src.domains.conversations.exchange_history_models import ExchangeAuthor, ExchangeRecord
from src.domains.conversations.exchange_recall import keep_turn_vector, recall_exchanges
from src.domains.conversations.models import Conversation, ConversationMessage
from src.domains.memories.models import MEMORY_EMBEDDING_DIMENSIONS
from src.domains.users.models import User

pytestmark = pytest.mark.integration

_T0 = datetime(2026, 11, 1, 9, 0, tzinfo=UTC)


def _vector(*weights: float) -> list[float]:
    """A vector whose first components are the given weights."""
    vector = [0.0] * EXCHANGE_HISTORY_VECTOR_DIMENSIONS
    for index, weight in enumerate(weights):
        vector[index] = weight
    return vector


#: What the person says now, and vectors at a known closeness to it.
_NOW = _vector(1.0, 0.0)
_SAME = _vector(1.0, 0.0)  # cosine 1.00
_CLOSE = _vector(1.0, 0.3)  # cosine 0.96
_NEAR = _vector(1.0, 0.6)  # cosine 0.86
_FAR = _vector(0.0, 1.0)  # cosine 0.00
_FLOOR = 0.8
#: A ceiling no similarity reaches: what resembles is told apart from what repeats only
#: where a test is about it.
_NEVER_THE_SAME_REQUEST = 1.01
#: A reading depth no test account reaches: the bound is told apart only where a test
#: is about it.
_EVERY_MESSAGE = 1_000


async def _account(session: AsyncSession, name: str) -> tuple[User, Conversation]:
    user = User(email=f"{name}@test.local", hashed_password="x", is_active=True)
    session.add(user)
    await session.flush()
    main = Conversation(id=user.id, user_id=user.id, kind=ConversationKind.MAIN)
    session.add(main)
    await session.flush()
    return user, main


def _said(
    session: AsyncSession,
    user: User,
    words: str,
    *,
    minutes: int,
    vector: list[float] | None = None,
    run_id: str | None = None,
    said_in: UUID | None = None,
    author: ExchangeAuthor = ExchangeAuthor.PERSON,
    automated: bool = False,
    message_id: UUID | None = None,
) -> ExchangeRecord:
    """One kept exchange; ``run_id`` defaults to a turn of its own."""
    record = ExchangeRecord(
        user_id=user.id,
        message_id=message_id or uuid4(),
        conversation_id=said_in or user.id,
        run_id=run_id if run_id is not None else f"run-{uuid4().hex[:8]}",
        author=author,
        automated=automated,
        words=words,
        written_at=_T0 + timedelta(minutes=minutes),
        embedding=vector,
    )
    session.add(record)
    return record


def _turn(
    session: AsyncSession,
    user: User,
    asked: str,
    answered: str | None,
    *,
    minutes: int,
    vector: list[float] | None,
    **where: UUID,
) -> str:
    """A whole turn of the history: the person's words, then LIA's answer a minute later."""
    run_id = f"run-{uuid4().hex[:8]}"
    _said(session, user, asked, minutes=minutes, vector=vector, run_id=run_id, **where)
    if answered is not None:
        _said(
            session,
            user,
            answered,
            minutes=minutes + 1,
            run_id=run_id,
            author=ExchangeAuthor.LIA,
            **where,
        )
    return run_id


async def _recall(
    session: AsyncSession,
    user: User,
    *,
    limit: int = 3,
    min_score: float = _FLOOR,
    excluding_run: str | None = None,
    current_discussion: UUID | None = None,
    turns_in_view: int = 10,
    same_request_score: float = _NEVER_THE_SAME_REQUEST,
    scan_max: int = _EVERY_MESSAGE,
) -> list[tuple[str, str | None]]:
    """What the door recalls for ``_NOW``: the person's words and LIA's answer, in its order."""
    recalled = await recall_exchanges(
        session,
        user.id,
        _NOW,
        limit=limit,
        min_score=min_score,
        excluding_run=excluding_run,
        current_discussion=current_discussion,
        turns_in_view=turns_in_view,
        same_request_score=same_request_score,
        scan_max=scan_max,
    )
    return [(exchange.words, exchange.answer) for exchange in recalled]


def test_the_turn_s_vector_fits_the_column_it_is_kept_in() -> None:
    """One provider vector, two columns: widening one without the other loses every write."""
    assert EXCHANGE_HISTORY_VECTOR_DIMENSIONS == MEMORY_EMBEDDING_DIMENSIONS
    assert ExchangeRecord.__table__.c.embedding.type.dim == EXCHANGE_HISTORY_VECTOR_DIMENSIONS


class TestWhatComesBack:
    async def test_the_exchanges_closest_to_what_is_said_come_back_with_lia_s_answer(
        self, async_session: AsyncSession
    ) -> None:
        user, _main = await _account(async_session, "recall-closest")
        _turn(async_session, user, "Near question", "Near answer", minutes=1, vector=_NEAR)
        close_turn = _turn(
            async_session, user, "Close question", "Close answer", minutes=10, vector=_CLOSE
        )
        _turn(async_session, user, "Far question", "Far answer", minutes=20, vector=_FAR)
        await async_session.commit()

        recalled = await recall_exchanges(
            async_session,
            user.id,
            _NOW,
            limit=3,
            min_score=_FLOOR,
            excluding_run=None,
            current_discussion=None,
            turns_in_view=10,
            same_request_score=_NEVER_THE_SAME_REQUEST,
            scan_max=_EVERY_MESSAGE,
        )

        assert [(exchange.words, exchange.answer) for exchange in recalled] == [
            ("Close question", "Close answer"),
            ("Near question", "Near answer"),
        ]
        close = recalled[0]
        # The turn it belongs to: what its reader asks the registers about.
        assert close.run_id == close_turn
        assert close.said_at == _T0 + timedelta(minutes=10)
        assert close.answered_at == _T0 + timedelta(minutes=11)
        assert 0.95 < close.score < 0.97
        assert 0.85 < recalled[1].score < 0.87

    async def test_at_most_the_asked_number_come_back_the_closest_first(
        self, async_session: AsyncSession
    ) -> None:
        user, _main = await _account(async_session, "recall-limit")
        _turn(async_session, user, "Near", "…", minutes=1, vector=_NEAR)
        _turn(async_session, user, "Same", "…", minutes=2, vector=_SAME)
        _turn(async_session, user, "Close", "…", minutes=3, vector=_CLOSE)
        await async_session.commit()

        assert [words for words, _ in await _recall(async_session, user, limit=2)] == [
            "Same",
            "Close",
        ]
        assert await _recall(async_session, user, limit=0) == []

    async def test_an_exchange_whose_answer_was_not_kept_comes_back_alone(
        self, async_session: AsyncSession
    ) -> None:
        user, _main = await _account(async_session, "recall-no-answer")
        _turn(async_session, user, "Asked, never answered", None, minutes=1, vector=_CLOSE)
        await async_session.commit()

        recalled = await recall_exchanges(
            async_session,
            user.id,
            _NOW,
            limit=3,
            min_score=_FLOOR,
            excluding_run=None,
            current_discussion=None,
            turns_in_view=10,
            same_request_score=_NEVER_THE_SAME_REQUEST,
            scan_max=_EVERY_MESSAGE,
        )

        assert [(exchange.answer, exchange.answered_at) for exchange in recalled] == [(None, None)]

    async def test_the_answer_that_followed_is_the_last_one_of_its_turn(
        self, async_session: AsyncSession
    ) -> None:
        """A turn LIA asked a question in holds two of its messages: the last is its answer."""
        user, _main = await _account(async_session, "recall-last-answer")
        run_id = _turn(async_session, user, "Send it", "Shall I send it?", minutes=1, vector=_CLOSE)
        _said(async_session, user, "Yes", minutes=3, run_id=run_id)
        _said(async_session, user, "Sent.", minutes=4, run_id=run_id, author=ExchangeAuthor.LIA)
        await async_session.commit()

        assert await _recall(async_session, user) == [("Send it", "Sent.")]

    async def test_the_same_words_said_several_times_come_back_once_the_latest(
        self, async_session: AsyncSession
    ) -> None:
        user, _main = await _account(async_session, "recall-repeated")
        _turn(async_session, user, "What is the weather?", "Rain", minutes=1, vector=_CLOSE)
        _turn(async_session, user, "  what is the WEATHER?", "Sun", minutes=50, vector=_CLOSE)
        _turn(async_session, user, "What is the weather?", "Snow", minutes=20, vector=_CLOSE)
        _turn(async_session, user, "Another close one", "Yes", minutes=5, vector=_NEAR)
        await async_session.commit()

        assert await _recall(async_session, user) == [
            ("  what is the WEATHER?", "Sun"),
            ("Another close one", "Yes"),
        ]

    async def test_only_the_account_s_most_recent_messages_are_ranked(
        self, async_session: AsyncSession
    ) -> None:
        """A turn's read is bounded as a history grows: the oldest are left to the search."""
        user, _main = await _account(async_session, "recall-depth")
        other, _theirs = await _account(async_session, "recall-depth-theirs")
        _turn(async_session, user, "The oldest, and the closest", "…", minutes=1, vector=_CLOSE)
        _turn(async_session, user, "Recent, near", "Said then", minutes=10, vector=_NEAR)
        _turn(async_session, user, "The latest, about something else", "…", minutes=20, vector=_FAR)
        # None of these is a message the recall could rank, so none uses the depth up:
        # LIA's rows (above), words that carry no vector, a replayed instruction, and
        # another account's messages, however recent.
        _said(async_session, user, "No vector was computed", minutes=30)
        _said(async_session, user, "Morning brief", minutes=31, vector=_SAME, automated=True)
        _turn(async_session, other, "Theirs, later still", "…", minutes=40, vector=_SAME)
        _turn(async_session, other, "Theirs again", "…", minutes=41, vector=_SAME)
        await async_session.commit()

        assert await _recall(async_session, user, scan_max=2) == [("Recent, near", "Said then")]
        assert [words for words, _ in await _recall(async_session, user, scan_max=3)] == [
            "The oldest, and the closest",
            "Recent, near",
        ]


class TestWhatNeverComesBack:
    async def test_the_same_request_issued_again(self, async_session: AsyncSession) -> None:
        """A routine asked once more wants a fresh answer: the one it got is not recalled."""
        user, _main = await _account(async_session, "recall-same-request")
        _turn(async_session, user, "Asked word for word", "Stale", minutes=1, vector=_SAME)
        _turn(async_session, user, "Asked nearly the same", "Stale too", minutes=2, vector=_CLOSE)
        _turn(async_session, user, "Spoken of again", "What was said", minutes=3, vector=_NEAR)
        await async_session.commit()

        assert await _recall(async_session, user, same_request_score=0.9) == [
            ("Spoken of again", "What was said")
        ]
        # The ceiling itself is the same request: at 1.0 the word-for-word one stays out.
        assert [
            words for words, _ in await _recall(async_session, user, same_request_score=1.0)
        ] == [
            "Asked nearly the same",
            "Spoken of again",
        ]

    async def test_the_turn_s_own_message(self, async_session: AsyncSession) -> None:
        user, _main = await _account(async_session, "recall-own-turn")
        this_run = _turn(async_session, user, "What I say now", None, minutes=9, vector=_SAME)
        _turn(async_session, user, "What I said before", "Noted", minutes=1, vector=_CLOSE)
        await async_session.commit()

        assert await _recall(async_session, user, excluding_run=this_run) == [
            ("What I said before", "Noted")
        ]

    async def test_a_message_no_vector_was_computed_for(self, async_session: AsyncSession) -> None:
        user, _main = await _account(async_session, "recall-no-vector")
        _turn(async_session, user, "Adopted at the upgrade", "…", minutes=1, vector=None)
        await async_session.commit()

        assert await _recall(async_session, user) == []

    async def test_a_routine_s_replayed_instruction(self, async_session: AsyncSession) -> None:
        user, _main = await _account(async_session, "recall-routine")
        _said(async_session, user, "Morning brief", minutes=1, vector=_SAME, automated=True)
        await async_session.commit()

        assert await _recall(async_session, user) == []

    async def test_what_lia_said_is_never_the_match(self, async_session: AsyncSession) -> None:
        """The person's words are matched; LIA's come back only as the answer to them."""
        user, _main = await _account(async_session, "recall-lia-row")
        _said(
            async_session,
            user,
            "A notification of LIA's own",
            minutes=1,
            vector=_SAME,
            author=ExchangeAuthor.LIA,
        )
        await async_session.commit()

        assert await _recall(async_session, user) == []

    async def test_the_history_of_an_account_that_switched_it_off(
        self, async_session: AsyncSession
    ) -> None:
        user, _main = await _account(async_session, "recall-switched-off")
        user.exchange_history_enabled = False
        _turn(async_session, user, "Kept before the switch", "…", minutes=1, vector=_SAME)
        await async_session.commit()

        assert await _recall(async_session, user) == []

    async def test_another_account_s_exchanges(self, async_session: AsyncSession) -> None:
        user, _main = await _account(async_session, "recall-mine")
        other, _theirs = await _account(async_session, "recall-theirs")
        _turn(async_session, other, "Their question", "Their answer", minutes=1, vector=_SAME)
        shared_run = _turn(async_session, user, "My question", None, minutes=2, vector=_CLOSE)
        # A run identifier is no boundary between accounts: their answer is never mine.
        _said(
            async_session,
            other,
            "Their answer under my run's name",
            minutes=3,
            run_id=shared_run,
            author=ExchangeAuthor.LIA,
        )
        await async_session.commit()

        assert await _recall(async_session, user) == [("My question", None)]


class TestWhatTheModelAlreadyReads:
    async def test_the_last_turns_of_the_discussion_on_screen_are_not_recalled(
        self, async_session: AsyncSession
    ) -> None:
        """What the model still reads of this discussion is left out; what it no longer reads is not."""
        user, main = await _account(async_session, "recall-in-view")
        elsewhere = Conversation(
            user_id=user.id, kind=ConversationKind.SECONDARY, title="Elsewhere"
        )
        async_session.add(elsewhere)
        await async_session.flush()
        other_discussion = elsewhere.id
        # Said in Main before it was reset: its messages are gone, the history kept them.
        _turn(
            async_session, user, "Before the reset", "…", minutes=1, vector=_CLOSE, said_in=main.id
        )
        # Still in Main, three turns: the model reads the last two.
        for minute, words in ((10, "Third from last"), (20, "Second from last"), (30, "Now")):
            shown = ConversationMessage(
                conversation_id=main.id,
                role="user",
                content=words,
                created_at=_T0 + timedelta(minutes=minute),
            )
            async_session.add(shown)
            await async_session.flush()
            _said(
                async_session,
                user,
                words,
                minutes=minute,
                vector=_NEAR,
                said_in=main.id,
                message_id=shown.id,
            )
        # A hidden row of Main (a run's brief) is no turn the model reads, and neither is
        # an answer of LIA: a turn is counted by the words of the person that open it.
        async_session.add_all(
            [
                ConversationMessage(
                    conversation_id=main.id,
                    role="user",
                    content="A run's brief",
                    hidden=True,
                    created_at=_T0 + timedelta(minutes=25),
                ),
                ConversationMessage(
                    conversation_id=main.id,
                    role="assistant",
                    content="An answer of LIA",
                    created_at=_T0 + timedelta(minutes=31),
                ),
            ]
        )
        # Said meanwhile in another discussion: the model reads none of it here, and the
        # turns that discussion still shows say nothing of what Main shows.
        _turn(
            async_session,
            user,
            "Elsewhere, just now",
            "…",
            minutes=29,
            vector=_SAME,
            said_in=other_discussion,
        )
        async_session.add_all(
            [
                ConversationMessage(
                    conversation_id=other_discussion,
                    role="user",
                    content="Shown elsewhere",
                    created_at=_T0 + timedelta(minutes=minute),
                )
                for minute in (40, 41)
            ]
        )
        await async_session.commit()

        recalled = await _recall(
            async_session, user, limit=10, current_discussion=main.id, turns_in_view=2
        )

        assert [words for words, _ in recalled] == [
            "Elsewhere, just now",
            "Before the reset",
            "Third from last",
        ]

    async def test_a_discussion_with_nothing_shown_leaves_nothing_out(
        self, async_session: AsyncSession
    ) -> None:
        user, main = await _account(async_session, "recall-empty-view")
        _turn(
            async_session, user, "Before the reset", "…", minutes=1, vector=_CLOSE, said_in=main.id
        )
        await async_session.commit()

        recalled = await _recall(async_session, user, current_discussion=main.id, turns_in_view=5)

        assert [words for words, _ in recalled] == ["Before the reset"]


class TestKeepingATurnsVector:
    async def test_the_vector_goes_to_the_person_s_words_of_that_turn_and_makes_them_recallable(
        self, async_session: AsyncSession
    ) -> None:
        user, _main = await _account(async_session, "keep-vector")
        run_id = _turn(
            async_session, user, "What I asked", "What LIA answered", minutes=1, vector=None
        )
        _turn(async_session, user, "Another turn", "…", minutes=5, vector=None)
        await async_session.commit()
        assert await _recall(async_session, user) == []

        kept = await keep_turn_vector(async_session, user.id, run_id, _CLOSE)
        await async_session.commit()

        assert kept is True
        assert await _recall(async_session, user) == [("What I asked", "What LIA answered")]
        with_a_vector = await async_session.scalars(
            select(ExchangeRecord.words).where(ExchangeRecord.embedding.is_not(None))
        )
        assert list(with_a_vector) == ["What I asked"]

    async def test_a_vector_already_kept_is_never_replaced(
        self, async_session: AsyncSession
    ) -> None:
        user, _main = await _account(async_session, "keep-once")
        run_id = _turn(async_session, user, "Asked once", None, minutes=1, vector=None)
        await async_session.commit()

        first = await keep_turn_vector(async_session, user.id, run_id, _CLOSE)
        second = await keep_turn_vector(async_session, user.id, run_id, _FAR)
        await async_session.commit()

        assert (first, second) == (True, False)
        assert await _recall(async_session, user) == [("Asked once", None)]

    async def test_only_the_first_words_of_the_turn_take_it(
        self, async_session: AsyncSession
    ) -> None:
        """Words the person added while LIA worked belong to the turn, not to its vector."""
        user, _main = await _account(async_session, "keep-first")
        run_id = _turn(async_session, user, "The question", None, minutes=1, vector=None)
        _said(async_session, user, "Words added meanwhile", minutes=2, run_id=run_id)
        await async_session.commit()

        await keep_turn_vector(async_session, user.id, run_id, _CLOSE)
        await async_session.commit()

        assert await _recall(async_session, user) == [("The question", None)]

    async def test_nothing_is_kept_for_a_replayed_instruction_or_another_account_s_turn(
        self, async_session: AsyncSession
    ) -> None:
        user, _main = await _account(async_session, "keep-not-mine")
        other, _theirs = await _account(async_session, "keep-theirs")
        _said(async_session, user, "Morning brief", minutes=1, run_id="routine", automated=True)
        _said(async_session, other, "Their words", minutes=2, run_id="their-run")
        # A turn LIA opened by itself holds no words of the person to give a vector to.
        _said(
            async_session,
            user,
            "A notification",
            minutes=3,
            run_id="lia-alone",
            author=ExchangeAuthor.LIA,
        )
        await async_session.commit()

        assert await keep_turn_vector(async_session, user.id, "routine", _SAME) is False
        assert await keep_turn_vector(async_session, user.id, "their-run", _SAME) is False
        assert await keep_turn_vector(async_session, user.id, "lia-alone", _SAME) is False
        assert await keep_turn_vector(async_session, user.id, "no-such-run", _SAME) is False
        await async_session.commit()
        kept = await async_session.scalar(
            select(ExchangeRecord.id).where(ExchangeRecord.embedding.is_not(None))
        )
        assert kept is None
