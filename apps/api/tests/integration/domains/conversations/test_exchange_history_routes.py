"""The person's exchange history, through the real routes and PostgreSQL (ADR-416).

They read whether what is said is kept, for how many days and how much the history
holds; they switch it, set their own count, and empty it. Every answer is the state
after the act, read from the database: the screen never works a figure out.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import (
    CONVERSATION_SEARCH_MAX_LENGTH,
    CONVERSATION_SEARCH_MIN_LENGTH,
    EXCHANGE_HISTORY_LIST_PAGE_SIZE_DEFAULT,
    EXCHANGE_HISTORY_LIST_PAGE_SIZE_MAX,
    EXCHANGE_HISTORY_LIST_WORDS_MAX_CHARS,
    EXCHANGE_HISTORY_RETENTION_DAYS_DEFAULT,
    EXCHANGE_HISTORY_RETENTION_DAYS_MAX,
    EXCHANGE_HISTORY_RETENTION_DAYS_MIN,
)
from src.core.dependencies import get_db
from src.core.i18n_api_messages import APIMessages
from src.core.session_dependencies import get_current_active_session
from src.domains.conversations.exchange_history_models import ExchangeAuthor, ExchangeRecord
from src.domains.conversations.exchange_history_router import router
from src.domains.users.models import User

pytestmark = pytest.mark.integration

_SETTINGS = "/exchange-history/settings"
_HISTORY = "/exchange-history"
_T0 = datetime(2026, 11, 1, 9, 0, tzinfo=UTC)


@asynccontextmanager
async def _client(async_session: AsyncSession, user: User) -> AsyncIterator[httpx.AsyncClient]:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: async_session
    app.dependency_overrides[get_current_active_session] = lambda: user
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client


async def _someone_else(async_session: AsyncSession) -> User:
    other = User(
        email=f"other-{uuid4().hex[:6]}@example.com",
        hashed_password="x",
        is_active=True,
        is_superuser=False,
        full_name="Another account",
    )
    async_session.add(other)
    await async_session.flush()
    return other


async def _hold(async_session: AsyncSession, owner: User, count: int) -> None:
    async_session.add_all(
        [
            ExchangeRecord(
                user_id=owner.id,
                message_id=uuid4(),
                conversation_id=uuid4(),
                author=ExchangeAuthor.PERSON,
                words=f"Said {index}",
                written_at=datetime.now(UTC),
            )
            for index in range(count)
        ]
    )
    await async_session.flush()


async def _held(async_session: AsyncSession, owner: User) -> int:
    return int(
        await async_session.scalar(
            select(func.count())
            .select_from(ExchangeRecord)
            .where(ExchangeRecord.user_id == owner.id)
        )
        or 0
    )


def _state(*, enabled: bool, days: int, total: int) -> dict[str, object]:
    return {
        "enabled": enabled,
        "retention_days": days,
        "retention_days_min": EXCHANGE_HISTORY_RETENTION_DAYS_MIN,
        "retention_days_max": EXCHANGE_HISTORY_RETENTION_DAYS_MAX,
        "search_min_chars": CONVERSATION_SEARCH_MIN_LENGTH,
        "search_max_chars": CONVERSATION_SEARCH_MAX_LENGTH,
        "total": total,
    }


class TestReadingTheSettings:
    async def test_they_say_the_switch_the_count_its_bounds_and_the_exact_size(
        self, async_session: AsyncSession, test_user: User
    ) -> None:
        other = await _someone_else(async_session)
        await _hold(async_session, test_user, 3)
        await _hold(async_session, other, 5)
        await async_session.commit()

        async with _client(async_session, test_user) as client:
            answer = await client.get(_SETTINGS)

        assert answer.status_code == 200
        assert answer.json() == _state(
            enabled=True, days=EXCHANGE_HISTORY_RETENTION_DAYS_DEFAULT, total=3
        )


class TestWhatThePersonDecides:
    async def test_switching_the_history_off_keeps_what_it_holds(
        self, async_session: AsyncSession, test_user: User
    ) -> None:
        await _hold(async_session, test_user, 2)
        await async_session.commit()

        async with _client(async_session, test_user) as client:
            answer = await client.patch(_SETTINGS, json={"enabled": False})
            read_again = await client.get(_SETTINGS)

        expected = _state(enabled=False, days=EXCHANGE_HISTORY_RETENTION_DAYS_DEFAULT, total=2)
        assert (answer.status_code, answer.json()) == (200, expected)
        assert read_again.json() == expected

    async def test_setting_the_count_leaves_the_switch_alone(
        self, async_session: AsyncSession, test_user: User
    ) -> None:
        async with _client(async_session, test_user) as client:
            await client.patch(_SETTINGS, json={"enabled": False})
            answer = await client.patch(_SETTINGS, json={"retention_days": 30})

        assert (answer.status_code, answer.json()) == (
            200,
            _state(enabled=False, days=30, total=0),
        )

    async def test_both_are_written_in_one_request(
        self, async_session: AsyncSession, test_user: User
    ) -> None:
        async with _client(async_session, test_user) as client:
            await client.patch(_SETTINGS, json={"enabled": False})
            answer = await client.patch(_SETTINGS, json={"enabled": True, "retention_days": 7})

        assert answer.json() == _state(enabled=True, days=7, total=0)

    @pytest.mark.parametrize(
        "body",
        [
            {},
            {"retention_days": EXCHANGE_HISTORY_RETENTION_DAYS_MIN - 1},
            {"retention_days": EXCHANGE_HISTORY_RETENTION_DAYS_MAX + 1},
            {"retention_days": 12.5},
            {"retention_days": "30"},
            {"retention_days": True},
            {"enabled": "yes"},
            {"enabled": 1},
            {"retention_days": None, "enabled": None},
        ],
    )
    async def test_a_change_that_is_none_or_out_of_bounds_is_refused_and_writes_nothing(
        self, async_session: AsyncSession, test_user: User, body: dict[str, object]
    ) -> None:
        async with _client(async_session, test_user) as client:
            answer = await client.patch(_SETTINGS, json=body)
            read_again = await client.get(_SETTINGS)

        assert answer.status_code == 422
        assert read_again.json() == _state(
            enabled=True, days=EXCHANGE_HISTORY_RETENTION_DAYS_DEFAULT, total=0
        )


class TestEmptyingTheHistory:
    async def test_it_erases_the_person_s_exchanges_and_no_one_else_s(
        self, async_session: AsyncSession, test_user: User
    ) -> None:
        other = await _someone_else(async_session)
        await _hold(async_session, test_user, 4)
        await _hold(async_session, other, 2)
        await async_session.commit()

        async with _client(async_session, test_user) as client:
            answer = await client.delete(_HISTORY)

        assert (answer.status_code, answer.json()) == (
            200,
            _state(enabled=True, days=EXCHANGE_HISTORY_RETENTION_DAYS_DEFAULT, total=0),
        )
        assert (await _held(async_session, test_user), await _held(async_session, other)) == (0, 2)

    async def test_emptying_an_empty_history_answers_the_same_state(
        self, async_session: AsyncSession, test_user: User
    ) -> None:
        async with _client(async_session, test_user) as client:
            answer = await client.delete(_HISTORY)

        assert (answer.status_code, answer.json()["total"]) == (200, 0)

    async def test_it_leaves_the_switch_and_the_count_as_the_person_set_them(
        self, async_session: AsyncSession, test_user: User
    ) -> None:
        await _hold(async_session, test_user, 1)
        await async_session.commit()

        async with _client(async_session, test_user) as client:
            await client.patch(_SETTINGS, json={"enabled": False, "retention_days": 14})
            answer = await client.delete(_HISTORY)

        assert answer.json() == _state(enabled=False, days=14, total=0)


def _say(
    async_session: AsyncSession,
    owner: User,
    words: str,
    *,
    minutes: int,
    author: ExchangeAuthor = ExchangeAuthor.PERSON,
) -> ExchangeRecord:
    record = ExchangeRecord(
        user_id=owner.id,
        message_id=uuid4(),
        conversation_id=uuid4(),
        author=author,
        words=words,
        written_at=_T0 + timedelta(minutes=minutes),
    )
    async_session.add(record)
    return record


class TestReadingTheList:
    """The memory screen lists what the history holds: who said it, when, the words."""

    async def test_the_list_is_the_person_s_own_newest_first(
        self, async_session: AsyncSession, test_user: User
    ) -> None:
        other = await _someone_else(async_session)
        asked = _say(async_session, test_user, "When is the next train?", minutes=1)
        _say(async_session, test_user, "At **14:05**.", minutes=2, author=ExchangeAuthor.LIA)
        _say(async_session, other, "Theirs", minutes=3)
        await async_session.commit()

        async with _client(async_session, test_user) as client:
            answer = await client.get(_HISTORY)

        assert answer.status_code == 200, answer.text
        body = answer.json()
        assert [(row["author"], row["words"]) for row in body["items"]] == [
            ("lia", "At **14:05**."),
            ("person", "When is the next train?"),
        ]
        assert body["has_more"] is False and body["next_cursor"] is None
        assert body["items"][-1] == {
            "id": str(asked.id),
            "author": "person",
            "written_at": "2026-11-01T09:01:00Z",
            "words": "When is the next train?",
            "cut_before": False,
            "cut_after": False,
            "automated": False,
        }

    async def test_the_next_page_resumes_where_the_cursor_says(
        self, async_session: AsyncSession, test_user: User
    ) -> None:
        for minute in range(1, 6):
            _say(async_session, test_user, f"said {minute}", minutes=minute)
        await async_session.commit()

        async with _client(async_session, test_user) as client:
            first = (await client.get(_HISTORY, params={"limit": 2})).json()
            second = (
                await client.get(_HISTORY, params={"limit": 2, "cursor": first["next_cursor"]})
            ).json()
            third = (
                await client.get(_HISTORY, params={"limit": 2, "cursor": second["next_cursor"]})
            ).json()

        assert [first["has_more"], second["has_more"], third["has_more"]] == [True, True, False]
        assert [row["words"] for page in (first, second, third) for row in page["items"]] == [
            "said 5",
            "said 4",
            "said 3",
            "said 2",
            "said 1",
        ]
        assert third["next_cursor"] is None

    async def test_a_search_narrows_the_list_and_a_long_text_says_its_cut(
        self, async_session: AsyncSession, test_user: User
    ) -> None:
        long_answer = "filler " * 300 + "the Copper Lanterns quote"
        _say(async_session, test_user, long_answer, minutes=1, author=ExchangeAuthor.LIA)
        _say(async_session, test_user, "Nothing about it", minutes=2)
        await async_session.commit()

        async with _client(async_session, test_user) as client:
            answer = await client.get(_HISTORY, params={"q": "COPPER lanterns"})

        (found,) = answer.json()["items"]
        assert len(found["words"]) == EXCHANGE_HISTORY_LIST_WORDS_MAX_CHARS
        assert found["words"].endswith("the Copper Lanterns quote")
        assert (found["cut_before"], found["cut_after"]) == (True, False)

    async def test_the_page_size_is_held_to_its_published_bounds(
        self, async_session: AsyncSession, test_user: User
    ) -> None:
        for minute in range(EXCHANGE_HISTORY_LIST_PAGE_SIZE_DEFAULT + 1):
            _say(async_session, test_user, f"said {minute}", minutes=minute)
        await async_session.commit()

        async with _client(async_session, test_user) as client:
            default = await client.get(_HISTORY)
            too_many = await client.get(
                _HISTORY, params={"limit": EXCHANGE_HISTORY_LIST_PAGE_SIZE_MAX + 1}
            )
            none = await client.get(_HISTORY, params={"limit": 0})

        assert len(default.json()["items"]) == EXCHANGE_HISTORY_LIST_PAGE_SIZE_DEFAULT
        assert default.json()["has_more"] is True
        assert (too_many.status_code, none.status_code) == (422, 422)

    @pytest.mark.parametrize(
        "term",
        [
            pytest.param("d" * (CONVERSATION_SEARCH_MIN_LENGTH - 1), id="too short"),
            pytest.param("d" * (CONVERSATION_SEARCH_MAX_LENGTH + 1), id="too long"),
            pytest.param(" " * CONVERSATION_SEARCH_MIN_LENGTH, id="blank"),
        ],
    )
    async def test_a_term_that_cannot_be_searched_is_refused(
        self, async_session: AsyncSession, test_user: User, term: str
    ) -> None:
        async with _client(async_session, test_user) as client:
            answer = await client.get(_HISTORY, params={"q": term})

        assert answer.status_code == 422

    async def test_the_search_bounds_the_settings_publish_are_the_ones_the_list_enforces(
        self, async_session: AsyncSession, test_user: User
    ) -> None:
        async with _client(async_session, test_user) as client:
            published = (await client.get(_SETTINGS)).json()
            shortest, longest = published["search_min_chars"], published["search_max_chars"]
            answers = {
                length: (await client.get(_HISTORY, params={"q": "x" * length})).status_code
                for length in (shortest - 1, shortest, longest, longest + 1)
            }

        assert answers == {shortest - 1: 422, shortest: 200, longest: 200, longest + 1: 422}

    async def test_a_damaged_cursor_is_refused_in_the_person_s_language(
        self, async_session: AsyncSession, test_user: User
    ) -> None:
        async with _client(async_session, test_user) as client:
            answer = await client.get(_HISTORY, params={"cursor": "not-a-cursor"})

        assert answer.status_code == 400
        assert answer.json()["detail"] == APIMessages.conversation_history_cursor_invalid()


class TestReadingOneExchange:
    async def test_a_long_exchange_is_read_whole(
        self, async_session: AsyncSession, test_user: User
    ) -> None:
        long_answer = "The beginning. " + "filler " * 300 + "The end."
        kept = _say(async_session, test_user, long_answer, minutes=1, author=ExchangeAuthor.LIA)
        await async_session.commit()

        async with _client(async_session, test_user) as client:
            listed = (await client.get(_HISTORY)).json()["items"][0]
            whole = await client.get(f"{_HISTORY}/{kept.id}")

        assert listed["cut_after"] is True and len(listed["words"]) < len(long_answer)
        assert whole.status_code == 200, whole.text
        assert whole.json() == {**listed, "words": long_answer, "cut_after": False}

    async def test_another_account_s_exchange_and_an_unknown_one_answer_alike(
        self, async_session: AsyncSession, test_user: User
    ) -> None:
        other = await _someone_else(async_session)
        theirs = _say(async_session, other, "Theirs", minutes=1)
        await async_session.commit()

        async with _client(async_session, test_user) as client:
            not_mine = await client.get(f"{_HISTORY}/{theirs.id}")
            unknown = await client.get(f"{_HISTORY}/{uuid4()}")
            no_identifier = await client.get(f"{_HISTORY}/not-an-identifier")

        assert (not_mine.status_code, unknown.status_code) == (404, 404)
        assert not_mine.json()["detail"] == unknown.json()["detail"]
        assert no_identifier.status_code == 422

    async def test_the_settings_are_never_read_as_an_exchange(
        self, async_session: AsyncSession, test_user: User
    ) -> None:
        """`/settings` is declared before `/{exchange_id}`: the screen's first read stays its own."""
        async with _client(async_session, test_user) as client:
            answer = await client.get(_SETTINGS)

        assert answer.status_code == 200 and "retention_days" in answer.json()
