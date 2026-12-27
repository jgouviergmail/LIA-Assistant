"""What the memory screen lists of the exchange history, on PostgreSQL (ADR-416 amendment).

The person reads their own history there: what was said, by whom and when, the newest
first, page after page, searched by its words. The order, the resumption, the folding of
the search and the cut of a long text are SQL, so they are proven where they run.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.conversations.exchange_history_models import ExchangeAuthor, ExchangeRecord
from src.domains.conversations.exchange_listing import (
    ListedExchange,
    count_exchanges,
    list_exchanges,
    read_exchange,
)
from src.domains.users.models import User
from src.infrastructure.database.keyset import Keyset

pytestmark = pytest.mark.integration

_T0 = datetime(2026, 11, 1, 9, 0, tzinfo=UTC)
#: Wide enough for every short test sentence: the cut is told apart where a test is about it.
_WIDE = 500


async def _account(session: AsyncSession, name: str) -> User:
    user = User(email=f"{name}@test.local", hashed_password="x", is_active=True)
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
    row_id: UUID | None = None,
) -> ExchangeRecord:
    record = ExchangeRecord(
        id=row_id or uuid4(),
        user_id=user.id,
        message_id=uuid4(),
        conversation_id=uuid4(),
        author=author,
        automated=automated,
        words=words,
        written_at=_T0 + timedelta(minutes=minutes),
    )
    session.add(record)
    return record


async def _every_page(
    session: AsyncSession, owner: UUID, *, limit: int, search: str | None = None
) -> list[list[str]]:
    """Every page of the list, resumed as the screen resumes it; bounded, so it never hangs."""
    pages: list[list[str]] = []
    before: Keyset | None = None
    for _ in range(20):
        page = await list_exchanges(
            session, owner, limit=limit, width=_WIDE, before=before, search=search
        )
        pages.append([item.words for item in page.items])
        if not page.has_more:
            return pages
        last = page.items[-1]
        before = Keyset(at=last.written_at, id=last.id)
    pytest.fail("the list never reached its last page")


class TestWhatIsListed:
    async def test_the_account_s_own_exchanges_the_newest_first_with_who_said_them(
        self, async_session: AsyncSession
    ) -> None:
        user = await _account(async_session, "listing-mine")
        other = await _account(async_session, "listing-theirs")
        asked = _said(async_session, user, "When is the next train?", minutes=1)
        _said(async_session, user, "At 14:05.", minutes=2, author=ExchangeAuthor.LIA)
        _said(async_session, user, "Morning brief", minutes=3, automated=True)
        _said(async_session, other, "Theirs, later still", minutes=9)
        await async_session.commit()

        page = await list_exchanges(async_session, user.id, limit=10, width=_WIDE)

        assert [
            (item.words, item.author, item.automated, item.cut_before, item.cut_after)
            for item in page.items
        ] == [
            ("Morning brief", ExchangeAuthor.PERSON, True, False, False),
            ("At 14:05.", ExchangeAuthor.LIA, False, False, False),
            ("When is the next train?", ExchangeAuthor.PERSON, False, False, False),
        ]
        assert page.has_more is False
        oldest = page.items[-1]
        assert (oldest.id, oldest.written_at) == (asked.id, _T0 + timedelta(minutes=1))

    async def test_a_history_switched_off_is_still_listed_to_its_owner(
        self, async_session: AsyncSession
    ) -> None:
        """The switch stops what ENTERS: what the history holds stays the person's to read."""
        user = await _account(async_session, "listing-off")
        user.exchange_history_enabled = False
        _said(async_session, user, "Kept before the switch", minutes=1)
        await async_session.commit()

        page = await list_exchanges(async_session, user.id, limit=10, width=_WIDE)

        assert [item.words for item in page.items] == ["Kept before the switch"]

    async def test_an_empty_history_is_an_empty_page(self, async_session: AsyncSession) -> None:
        user = await _account(async_session, "listing-empty")
        await async_session.commit()

        page = await list_exchanges(async_session, user.id, limit=10, width=_WIDE)

        assert (page.items, page.has_more) == ([], False)


class TestPages:
    async def test_a_page_resumes_exactly_after_the_last_exchange_also_at_equal_instants(
        self, async_session: AsyncSession
    ) -> None:
        user = await _account(async_session, "listing-pages")
        # Two pairs said at the same instant, each astride a page: the identifier ends
        # the order, so no exchange is served twice and none is skipped.
        _said(async_session, user, "e", minutes=5)
        _said(async_session, user, "d2", minutes=4, row_id=UUID(int=2))
        _said(async_session, user, "d1", minutes=4, row_id=UUID(int=1))
        _said(async_session, user, "c2", minutes=3, row_id=UUID(int=4))
        _said(async_session, user, "c1", minutes=3, row_id=UUID(int=3))
        _said(async_session, user, "a", minutes=1)
        await async_session.commit()

        assert await _every_page(async_session, user.id, limit=2) == [
            ["e", "d2"],
            ["d1", "c2"],
            ["c1", "a"],
        ]

    async def test_a_full_last_page_says_nothing_follows(self, async_session: AsyncSession) -> None:
        user = await _account(async_session, "listing-exact")
        for minute in (1, 2):
            _said(async_session, user, f"said {minute}", minutes=minute)
        await async_session.commit()

        page = await list_exchanges(async_session, user.id, limit=2, width=_WIDE)

        assert ([item.words for item in page.items], page.has_more) == (["said 2", "said 1"], False)


class TestSearching:
    async def test_words_are_found_whatever_their_case_and_accents(
        self, async_session: AsyncSession
    ) -> None:
        user = await _account(async_session, "listing-search")
        _said(async_session, user, "La RÉUNION est déplacée", minutes=1)
        _said(async_session, user, "Rien à voir", minutes=2)
        _said(async_session, user, "Une reunion demain ?", minutes=3, author=ExchangeAuthor.LIA)
        await async_session.commit()

        assert await _every_page(async_session, user.id, limit=10, search="réunion") == [
            ["Une reunion demain ?", "La RÉUNION est déplacée"]
        ]

    async def test_a_wildcard_typed_is_searched_as_itself(
        self, async_session: AsyncSession
    ) -> None:
        user = await _account(async_session, "listing-wildcard")
        _said(async_session, user, "A discount of 50% today", minutes=1)
        _said(async_session, user, "A discount of 50 euros", minutes=2)
        await async_session.commit()

        assert await _every_page(async_session, user.id, limit=10, search="50%") == [
            ["A discount of 50% today"]
        ]

    async def test_every_word_is_found_wherever_it_stands_and_the_count_agrees(
        self, async_session: AsyncSession
    ) -> None:
        """Every word of the search, in any order: the page and its count read ONE filter."""
        user = await _account(async_session, "listing-every-word")
        _said(async_session, user, "The quote for the roof came in", minutes=1)
        _said(
            async_session,
            user,
            "The ROOF first, the quote later",
            minutes=2,
            author=ExchangeAuthor.LIA,
        )
        _said(async_session, user, "A quote for the hotel", minutes=3)
        await async_session.commit()

        assert await _every_page(async_session, user.id, limit=10, search="quote roof") == [
            ["The ROOF first, the quote later", "The quote for the roof came in"]
        ]
        assert await count_exchanges(async_session, user.id, "quote roof") == 2
        assert await count_exchanges(async_session, user.id, "roof, quote!") == 2
        assert await count_exchanges(async_session, user.id, "roof quote hotel") == 0

    async def test_the_search_pages_like_the_list(self, async_session: AsyncSession) -> None:
        user = await _account(async_session, "listing-search-pages")
        for minute in range(1, 6):
            _said(async_session, user, f"quote number {minute}", minutes=minute)
            _said(async_session, user, f"something else {minute}", minutes=minute)
        await async_session.commit()

        assert await _every_page(async_session, user.id, limit=2, search="quote") == [
            ["quote number 5", "quote number 4"],
            ["quote number 3", "quote number 2"],
            ["quote number 1"],
        ]


class TestLongWords:
    async def test_a_long_text_is_listed_by_its_beginning_and_the_cut_is_said(
        self, async_session: AsyncSession
    ) -> None:
        user = await _account(async_session, "listing-long")
        long_answer = "The beginning. " + "filler " * 200 + "The end."
        _said(async_session, user, long_answer, minutes=1, author=ExchangeAuthor.LIA)
        _said(async_session, user, "x" * 40, minutes=2)
        await async_session.commit()

        page = await list_exchanges(async_session, user.id, limit=10, width=40)

        exact, cut = page.items
        # Exactly the width: nothing is cut, and nothing says it was.
        assert (exact.words, exact.cut_before, exact.cut_after) == ("x" * 40, False, False)
        assert (cut.words, cut.cut_before, cut.cut_after) == (long_answer[:40], False, True)

    async def test_a_search_lists_a_long_text_around_the_words_it_found(
        self, async_session: AsyncSession
    ) -> None:
        user = await _account(async_session, "listing-window")
        long_answer = "filler " * 100 + "the Copper Lanterns quote " + "filler " * 100
        _said(async_session, user, long_answer, minutes=1, author=ExchangeAuthor.LIA)
        _said(async_session, user, "Copper Lanterns, at the very beginning " + "z" * 300, minutes=2)
        _said(async_session, user, "y" * 300 + " at the very end: Copper Lanterns", minutes=3)
        await async_session.commit()

        page = await list_exchanges(
            async_session, user.id, limit=10, width=80, search="copper lanterns"
        )

        at_the_end, at_the_beginning, in_the_middle = page.items
        for item in page.items:
            assert len(item.words) == 80
            assert "Copper Lanterns" in item.words
        assert (in_the_middle.cut_before, in_the_middle.cut_after) == (True, True)
        assert (at_the_beginning.cut_before, at_the_beginning.cut_after) == (False, True)
        assert (at_the_end.cut_before, at_the_end.cut_after) == (True, False)
        # A window is a piece of the text itself, never a rewording of it.
        assert in_the_middle.words in long_answer

    async def test_a_search_of_several_words_lists_a_long_text_around_the_first_one_found(
        self, async_session: AsyncSession
    ) -> None:
        """The words stand far apart: the piece shows the first of them the text holds,
        whichever word of the search it is — placed as the search found it, whatever the
        case and the accents on either side."""
        user = await _account(async_session, "listing-window-words")
        long_answer = (
            "filler " * 60
            + "the Cópper kettle "
            + "filler " * 60
            + "and the Lantern at last "
            + "filler " * 60
        )
        _said(async_session, user, long_answer, minutes=1, author=ExchangeAuthor.LIA)
        await async_session.commit()

        page = await list_exchanges(
            async_session, user.id, limit=10, width=60, search="lantèrn cöpper"
        )

        (item,) = page.items
        assert "Cópper" in item.words and "Lantern" not in item.words
        assert (item.cut_before, item.cut_after) == (True, True)
        assert item.words in long_answer


class TestOneExchange:
    async def test_an_exchange_is_read_whole_by_its_owner_alone(
        self, async_session: AsyncSession
    ) -> None:
        user = await _account(async_session, "listing-whole")
        other = await _account(async_session, "listing-whole-theirs")
        long_answer = "The beginning. " + "filler " * 200 + "The end."
        kept = _said(async_session, user, long_answer, minutes=1, author=ExchangeAuthor.LIA)
        await async_session.commit()

        whole = await read_exchange(async_session, user.id, kept.id)

        assert whole == ListedExchange(
            id=kept.id,
            author=ExchangeAuthor.LIA,
            written_at=_T0 + timedelta(minutes=1),
            words=long_answer,
            cut_before=False,
            cut_after=False,
            automated=False,
        )
        assert await read_exchange(async_session, other.id, kept.id) is None
        assert await read_exchange(async_session, user.id, uuid4()) is None
