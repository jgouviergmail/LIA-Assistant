"""The airing alert on real PostgreSQL (Media, lot I): claimed once a TV day, at most once.

What must hold where only the database can prove it: two claims of one airing leave ONE winner;
a film is claimed once a TV day of the guide (a re-timed or a later airing that day claims
nothing, the next day's does), an earlier airing never; an opt-out written meanwhile claims
nothing; the opted-in accounts are listed in id order, inactive and deleted ones left out; a
person is read with their own clock and their guide's, or said why not; across two ticks an
airing is told once, and a crash between the claim and the push leaves it claimed and never
told twice; the person's hours on their own clock, an airing begun and the switch read on a tick.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.media import airing_alerts
from src.domains.media.airing_alerts import Person, load_person, tv_day_start
from src.domains.media.models import MediaPreferences, MediaWatchlistItem
from src.domains.media.preferences import opted_in_accounts, update_preferences
from src.domains.media.schemas import (
    MediaPreferencesUpdate,
    TvAiringResponse,
    TvBroadcastResponse,
    TvChannelResponse,
)
from src.domains.media.tv_airings import FilmAirings, GuideAirings
from src.domains.media.tv_genres import TvGenre
from src.domains.media.watchlist import FilmSnapshot, claim_airing, keep_film
from src.domains.users.models import User
from src.infrastructure.scheduler import media_airing_alerts_runs as runs
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration

PARIS = ZoneInfo("Europe/Paris")
#: 21:10 in Paris on the 27th: the evening of the guide's TV day (the claim's own instants).
EVENING = datetime(2026, 11, 27, 20, 10, tzinfo=UTC)
#: When an account was deleted: any instant of the past.
NOW = datetime(2026, 11, 27, 10, 0, tzinfo=UTC)
#: A tick at the first hour of the owner's hours, on their clock (UTC): the instance's hours.
TICK = datetime(2026, 11, 27, settings.media_airing_alert_start_hour, 0, tzinfo=UTC)
#: An airing due at that tick: within the instance's lead, an hour short of its end.
DUE = TICK + timedelta(hours=settings.media_airing_alert_lead_hours - 1)


async def _opt_in(engine: AsyncEngine, user: UUID, *, on: bool = True) -> None:
    async with AsyncSession(engine) as db:
        await update_preferences(
            db, user, "fr", MediaPreferencesUpdate(country="FR", airing_alerts=on)
        )
        await db.commit()


async def _keep(engine: AsyncEngine, user: UUID, tmdb_id: int = 7) -> MediaWatchlistItem:
    snapshot = FilmSnapshot(
        tmdb_id=tmdb_id,
        title="Le Film",
        original_title=None,
        release_date=date(2024, 2, 28),
        poster_path=None,
    )
    async with AsyncSession(engine, expire_on_commit=False) as db:
        item = await keep_film(db, user, snapshot)
        await db.commit()
    return item


async def _claim(engine: AsyncEngine, item: MediaWatchlistItem, start: datetime) -> bool:
    async with AsyncSession(engine) as db:
        won = await claim_airing(
            db,
            item_id=item.id,
            user_id=item.user_id,
            start=start,
            day_start=tv_day_start(start, PARIS),
        )
        await db.commit()
    return won


async def _told(engine: AsyncEngine, item: MediaWatchlistItem) -> datetime | None:
    async with AsyncSession(engine) as db:
        told: datetime | None = await db.scalar(
            select(MediaWatchlistItem.alerted_airing_at).where(MediaWatchlistItem.id == item.id)
        )
    return told


async def _set_user(engine: AsyncEngine, user: UUID, **values: Any) -> None:
    async with AsyncSession(engine) as db:
        await db.execute(update(User).where(User.id == user).values(**values))
        await db.commit()


class TestTheClaim:
    async def test_two_claims_of_one_airing_leave_one_winner(
        self, sessions: AsyncEngine, committed_user_ids: list[UUID]
    ) -> None:
        owner = await commit_owner(sessions, committed_user_ids)
        await _opt_in(sessions, owner)
        item = await _keep(sessions, owner)

        won = await asyncio.gather(_claim(sessions, item, EVENING), _claim(sessions, item, EVENING))

        assert sorted(won) == [False, True]
        assert await _told(sessions, item) == EVENING

    async def test_a_film_is_claimed_once_a_tv_day_and_never_backwards(
        self, sessions: AsyncEngine, committed_user_ids: list[UUID]
    ) -> None:
        owner = await commit_owner(sessions, committed_user_ids)
        await _opt_in(sessions, owner)
        item = await _keep(sessions, owner)
        assert await _claim(sessions, item, EVENING)

        retimed = await _claim(sessions, item, EVENING + timedelta(minutes=5))
        # 00:10 in Paris on the 28th: still the 27th's TV day.
        after_midnight = await _claim(sessions, item, EVENING + timedelta(hours=3))
        next_day = await _claim(sessions, item, EVENING + timedelta(days=1))
        earlier = await _claim(sessions, item, EVENING - timedelta(hours=1))

        assert (retimed, after_midnight, next_day, earlier) == (False, False, True, False)
        assert await _told(sessions, item) == EVENING + timedelta(days=1)

    async def test_an_opt_out_written_meanwhile_claims_nothing(
        self, sessions: AsyncEngine, committed_user_ids: list[UUID]
    ) -> None:
        owner = await commit_owner(sessions, committed_user_ids)
        await _opt_in(sessions, owner)
        item = await _keep(sessions, owner)
        await _opt_in(sessions, owner, on=False)

        assert await _claim(sessions, item, EVENING) is False
        assert await _told(sessions, item) is None

    async def test_a_row_of_another_account_is_never_claimed(
        self, sessions: AsyncEngine, committed_user_ids: list[UUID]
    ) -> None:
        owner = await commit_owner(sessions, committed_user_ids)
        stranger = await commit_owner(sessions, committed_user_ids)
        await _opt_in(sessions, owner)
        await _opt_in(sessions, stranger)
        item = await _keep(sessions, owner)

        async with AsyncSession(sessions) as db:
            won = await claim_airing(
                db,
                item_id=item.id,
                user_id=stranger,
                start=EVENING,
                day_start=tv_day_start(EVENING, PARIS),
            )
            await db.commit()

        assert won is False
        assert await _told(sessions, item) is None


class TestTheAccounts:
    async def test_the_opted_in_accounts_are_listed_in_order_inactive_and_deleted_left_out(
        self, sessions: AsyncEngine, committed_user_ids: list[UUID]
    ) -> None:
        mine = [await commit_owner(sessions, committed_user_ids) for _ in range(3)]
        for user in mine:
            await _opt_in(sessions, user)
        quiet = await commit_owner(sessions, committed_user_ids)
        await _opt_in(sessions, quiet, on=False)
        gone = await commit_owner(sessions, committed_user_ids)
        await _opt_in(sessions, gone)
        await _set_user(sessions, gone, is_active=False)
        deleted = await commit_owner(sessions, committed_user_ids)
        await _opt_in(sessions, deleted)
        await _set_user(sessions, deleted, deleted_at=NOW)

        listed: list[UUID] = []
        after: UUID | None = None
        async with AsyncSession(sessions) as db:
            while page := await opted_in_accounts(db, after=after, limit=2):
                listed.extend(page)
                after = page[-1]

        ours = [user for user in listed if user in {*mine, quiet, gone, deleted}]
        assert ours == sorted(mine)
        assert listed == sorted(listed)


class TestThePerson:
    async def test_a_person_is_read_with_their_clock_their_guide_s_and_their_films(
        self, sessions: AsyncEngine, committed_user_ids: list[UUID]
    ) -> None:
        owner = await commit_owner(sessions, committed_user_ids)
        await _set_user(sessions, owner, timezone="America/New_York")
        await _opt_in(sessions, owner)
        item = await _keep(sessions, owner)
        assert await _claim(sessions, item, EVENING)

        person = await load_person(owner)

        assert isinstance(person, Person)
        assert (person.code, person.zone, person.guide_zone) == (
            "FR",
            ZoneInfo("America/New_York"),
            PARIS,
        )
        assert [(film.id, film.alerted_airing_at) for film in person.films] == [(item.id, EVENING)]

    @pytest.mark.parametrize(
        "change", [{"is_active": False}, {"deleted_at": NOW}], ids=["inactive", "deleted"]
    )
    async def test_an_account_gone_is_inactive(
        self, sessions: AsyncEngine, committed_user_ids: list[UUID], change: dict[str, Any]
    ) -> None:
        owner = await commit_owner(sessions, committed_user_ids)
        await _opt_in(sessions, owner)
        await _set_user(sessions, owner, **change)

        assert await load_person(owner) == "inactive"

    async def test_an_account_that_never_chose_or_turned_off_is_opted_out(
        self, sessions: AsyncEngine, committed_user_ids: list[UUID]
    ) -> None:
        never = await commit_owner(sessions, committed_user_ids)
        off = await commit_owner(sessions, committed_user_ids)
        await _opt_in(sessions, off, on=False)

        assert (await load_person(never), await load_person(off)) == ("opted_out", "opted_out")

    async def test_a_country_no_longer_served_is_a_guide_not_read(
        self, sessions: AsyncEngine, committed_user_ids: list[UUID]
    ) -> None:
        owner = await commit_owner(sessions, committed_user_ids)
        await _opt_in(sessions, owner)
        # Withdrawn from the declared list since it was chosen: the row still names it.
        async with AsyncSession(sessions) as db:
            await db.execute(
                update(MediaPreferences)
                .where(MediaPreferences.user_id == owner)
                .values(country="ZZ")
            )
            await db.commit()

        assert await load_person(owner) == "guide_unread"


def _airing(start: datetime) -> TvAiringResponse:
    return TvAiringResponse(
        channel=TvChannelResponse(source_id="France2.fr", name="France 2", rank=2),
        broadcast=TvBroadcastResponse(
            channel_id="France2.fr",
            start_at=start,
            stop_at=start + timedelta(hours=2),
            title="Le Film",
            genre=TvGenre.MOVIE,
        ),
    )


@pytest.fixture
def tick(monkeypatch: pytest.MonkeyPatch, sessions: AsyncEngine) -> dict[str, Any]:
    """The sweep on the test database: its sessions committed; the guide, the push, the switch,
    the clock and the register doubled."""
    held: dict[str, Any] = {
        "sent": [],
        "push": None,
        "now": TICK,
        "airing_at": DUE,
        "enabled": True,
    }

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(sessions, expire_on_commit=False) as db:
            try:
                yield db
                await db.commit()
            except BaseException:
                await db.rollback()
                raise

    async def enabled(capability: object) -> bool:
        return bool(held["enabled"])

    async def airings_of(code: str, tmdb_ids: list[int], **asked: Any) -> GuideAirings:
        airing = _airing(held["airing_at"])
        films = {tmdb_id: FilmAirings(airings=[airing], total=1) for tmdb_id in tmdb_ids}
        return GuideAirings(films=films, covered_until=TICK + timedelta(days=4))

    async def send(**sent: Any) -> bool:
        failure: BaseException | None = held["push"]
        if failure is not None:
            raise failure
        held["sent"].append(sent)
        return True

    @asynccontextmanager
    async def collector(run_id: str) -> AsyncIterator[list[Any]]:
        yield []

    async def no_act(decision: Any) -> None:
        return None

    monkeypatch.setattr(airing_alerts, "get_db_context", session)
    monkeypatch.setattr(airing_alerts, "send_proactive_notification", send)
    monkeypatch.setattr(runs, "get_db_context", session)
    monkeypatch.setattr(runs, "is_capability_enabled", enabled)
    monkeypatch.setattr(runs, "airings_of", airings_of)
    monkeypatch.setattr(runs, "consultation_collector", collector)
    monkeypatch.setattr(runs, "record_surface_consultations", lambda **recorded: None)
    monkeypatch.setattr(runs, "record_decision", no_act)
    monkeypatch.setattr(runs, "_now", lambda: held["now"])
    return held


class TestTheTicks:
    async def test_an_airing_is_told_once_across_two_ticks(
        self, tick: dict[str, Any], sessions: AsyncEngine, committed_user_ids: list[UUID]
    ) -> None:
        owner = await commit_owner(sessions, committed_user_ids)
        await _opt_in(sessions, owner)
        item = await _keep(sessions, owner)

        first = await runs._serve(owner)
        second = await runs._serve(owner)

        assert (first, second) == ("served", "served")
        [sent] = tick["sent"]
        assert sent["target_id"] == str(item.id)
        assert await _told(sessions, item) == DUE

    async def test_a_crash_between_the_claim_and_the_push_is_never_told_twice(
        self, tick: dict[str, Any], sessions: AsyncEngine, committed_user_ids: list[UUID]
    ) -> None:
        owner = await commit_owner(sessions, committed_user_ids)
        await _opt_in(sessions, owner)
        item = await _keep(sessions, owner)
        tick["push"] = RuntimeError("the push was lost")

        with pytest.raises(RuntimeError):
            await runs._serve(owner)
        tick["push"] = None
        await runs._serve(owner)

        # Claimed before the push left: at most once, never twice.
        assert await _told(sessions, item) == DUE
        assert tick["sent"] == []

    async def test_an_account_turned_off_is_not_served(
        self, tick: dict[str, Any], sessions: AsyncEngine, committed_user_ids: list[UUID]
    ) -> None:
        owner = await commit_owner(sessions, committed_user_ids)
        await _opt_in(sessions, owner, on=False)
        await _keep(sessions, owner)

        assert await runs._serve(owner) == "opted_out"
        assert tick["sent"] == []

    async def test_outside_the_person_s_hours_nothing_is_claimed(
        self, tick: dict[str, Any], sessions: AsyncEngine, committed_user_ids: list[UUID]
    ) -> None:
        owner = await commit_owner(sessions, committed_user_ids)
        await _opt_in(sessions, owner)
        item = await _keep(sessions, owner)
        # The hour before their hours begin, on the owner's clock (UTC).
        tick["now"] = TICK - timedelta(hours=1)

        assert await runs._serve(owner) == "outside_hours"
        assert await _told(sessions, item) is None

    async def test_an_airing_begun_is_never_claimed(
        self, tick: dict[str, Any], sessions: AsyncEngine, committed_user_ids: list[UUID]
    ) -> None:
        owner = await commit_owner(sessions, committed_user_ids)
        await _opt_in(sessions, owner)
        item = await _keep(sessions, owner)
        tick["airing_at"] = TICK - timedelta(minutes=10)

        assert await runs._serve(owner) == "served"
        assert await _told(sessions, item) is None
        assert tick["sent"] == []

    async def test_a_section_switched_off_at_the_tick_claims_nothing(
        self, tick: dict[str, Any], sessions: AsyncEngine, committed_user_ids: list[UUID]
    ) -> None:
        owner = await commit_owner(sessions, committed_user_ids)
        await _opt_in(sessions, owner)
        item = await _keep(sessions, owner)
        tick["enabled"] = False

        assert await runs._serve(owner) == "switched_off"
        assert await _told(sessions, item) is None
