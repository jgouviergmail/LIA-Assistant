"""The airing alert of a kept film (Media, lot I): told once a TV day, on the person's own hours.

What must hold: per kept film, the earliest airing within the lead, not begun, on a TV day of the
guide no airing of it was told on (a re-timed broadcast, a timeshift channel's copy, a second
showing that day are the evening the person knows of), never moved back; only what starts before
the guide's identification stops (an airing not identified yet could be the earlier one); the
person's hours on their own clock, the hour said on it too, the link's TV day on the guide's; the
claim before the push, the push's explicit result counted, a lost claim never sent; the guide's
read filed in the person's register beside the act it is; the operator's switch read at the tick
and for each person; the sweep's pages followed to their end; one person's failure never stops the
others; the words in six languages, a third party's quoted literally.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest

from src.core.config import settings
from src.core.constants import MEDIA_AIRING_ALERTS_MISFIRE_GRACE_SECONDS
from src.core.i18n_media_alerts import airing_body
from src.domains.agents.effects.models import DecisionOutcome
from src.domains.media import airing_alerts
from src.domains.media.airing_alerts import (
    KeptFilm,
    Person,
    airing_url,
    due_airing,
    look_gap,
    tell_due,
    told_until,
    tv_day_start,
    within_hours,
)
from src.domains.media.preferences import AlertChoices, effective_alert
from src.domains.media.schemas import TvAiringResponse, TvBroadcastResponse, TvChannelResponse
from src.domains.media.tv_airings import FilmAirings, GuideAirings
from src.domains.media.tv_genres import TvGenre
from src.domains.shared.markdown_literal import markdown_literal
from src.domains.users.models import User
from src.infrastructure.observability.metrics_media import (
    media_airing_alert_people_total,
    media_airing_alerts_total,
)
from src.infrastructure.scheduler import media_airing_alerts_runs as runs
from src.infrastructure.startup.scheduler_jitter import jitter_seconds_for
from tests.unit.domains.media.tonight_doubles import PARIS

pytestmark = pytest.mark.unit

NEW_YORK = ZoneInfo("America/New_York")
TOKYO = ZoneInfo("Asia/Tokyo")
COVERED = datetime(2026, 12, 4, tzinfo=UTC)
#: The lead as the instance sets it: every instant below is relative to it.
LEAD = timedelta(hours=settings.media_airing_alert_lead_hours)
START_HOUR = settings.media_airing_alert_start_hour
END_HOUR = settings.media_airing_alert_end_hour
#: How far apart two looks of the sweep are, at most (its step, jitter and grace).
GAP = look_gap()


def _at(zone: ZoneInfo, hour: int, *, day: int = 27, minute: int = 0) -> datetime:
    """An instant of November ``day`` on ``zone``'s clock, as UTC."""
    return datetime(2026, 11, day, hour, minute, tzinfo=zone).astimezone(UTC)


#: The first hour of the person's own hours in Paris: inside them.
NOW = _at(PARIS, START_HOUR)
#: Due now: within the lead, an hour short of its end.
SOON = NOW + LEAD - timedelta(hours=1)
#: The pure rule's own arguments (no setting): ten in the morning, twelve hours ahead.
MORNING = _at(PARIS, 10)
AHEAD = timedelta(hours=12)


def _told_from(start: datetime) -> datetime:
    """An instant from which an airing starting at ``start`` is due: inside the lead."""
    return start - LEAD + timedelta(hours=1)


def _airing(
    start: datetime,
    *,
    source_id: str = "france2.fr",
    name: str = "France 2",
    title: str = "Le Film",
) -> TvAiringResponse:
    return TvAiringResponse(
        channel=TvChannelResponse(source_id=source_id, name=name, rank=2),
        broadcast=TvBroadcastResponse(
            channel_id=source_id,
            start_at=start,
            stop_at=start + timedelta(hours=2),
            title=title,
            genre=TvGenre.MOVIE,
        ),
    )


def _film(*, alerted: datetime | None = None, tmdb_id: int = 7, title: str = "Le Film") -> KeptFilm:
    return KeptFilm(id=uuid4(), tmdb_id=tmdb_id, title=title, alerted_airing_at=alerted)


def _person(
    *films: KeptFilm,
    zone: ZoneInfo = PARIS,
    guide_zone: ZoneInfo = PARIS,
    language: str = "fr",
    alert: AlertChoices | None = None,
) -> Person:
    user = User(id=uuid4(), email="person@example.test", language=language, timezone=zone.key)
    return Person(
        user=user,
        code="FR",
        guide_zone=guide_zone,
        zone=zone,
        films=list(films),
        # The instance's lead and hours, as a person who set none of their own has them.
        alert=alert or effective_alert(None),
    )


def _read(
    films: dict[int, list[TvAiringResponse]], *, undecided_from: datetime | None = None
) -> GuideAirings:
    return GuideAirings(
        films={key: FilmAirings(airings=rows, total=len(rows)) for key, rows in films.items()},
        covered_until=COVERED,
        undecided_from=undecided_from,
    )


def _count(counter: Any, outcome: str) -> float:
    value: float = counter.labels(outcome=outcome)._value.get()
    return value


class TestTheAiringToTell:
    def test_the_earliest_airing_by_the_horizon_and_not_begun(self) -> None:
        begun = _airing(MORNING - timedelta(minutes=50))
        evening = _airing(_at(PARIS, 21, minute=10))
        later = _airing(_at(PARIS, 21, minute=50))
        beyond = _airing(MORNING + AHEAD + timedelta(minutes=1))

        due = due_airing(
            _film(),
            [later, beyond, begun, evening],
            now=MORNING,
            until=MORNING + AHEAD,
            guide_zone=PARIS,
        )

        assert due is evening

    def test_an_airing_past_the_horizon_waits(self) -> None:
        beyond = _airing(MORNING + AHEAD + timedelta(minutes=1))

        assert (
            due_airing(_film(), [beyond], now=MORNING, until=MORNING + AHEAD, guide_zone=PARIS)
            is None
        )

    def test_a_film_is_told_once_a_tv_day_of_the_guide(self) -> None:
        film = _film(alerted=_at(PARIS, 21, minute=10))
        retimed = _airing(_at(PARIS, 21, minute=15))
        timeshift = _airing(_at(PARIS, 22, minute=10), source_id="france2plus1.fr")
        # 05:30 in Paris on the 28th: the 28th in UTC, still the 27th's TV day in Paris.
        small_hours = _airing(_at(PARIS, 5, day=28, minute=30))
        next_day = _airing(_at(PARIS, 6, day=28, minute=30))

        due = due_airing(
            film,
            [retimed, timeshift, small_hours, next_day],
            now=MORNING,
            until=_at(PARIS, 12, day=28),
            guide_zone=PARIS,
        )

        assert due is next_day

    def test_an_airing_earlier_than_the_one_told_is_never_told(self) -> None:
        film = _film(alerted=_at(PARIS, 8, day=28))
        earlier = _airing(_at(PARIS, 23))

        assert (
            due_airing(film, [earlier], now=MORNING, until=_at(PARIS, 12, day=28), guide_zone=PARIS)
            is None
        )


class TestAPersonsOwnLeadAndHours:
    """The lead and the hours are the person's: no instance setting decides for them."""

    #: Two hours ahead, from eight to ten in the evening: a person who set their own.
    OWN = AlertChoices(lead_hours=2, start_hour=8, end_hour=22)

    @pytest.mark.parametrize(
        ("hour", "inside"),
        [(7, False), (8, True), (21, True), (22, False)],
    )
    def test_their_hours_are_read_on_their_own_clock(self, hour: int, inside: bool) -> None:
        for zone in (PARIS, NEW_YORK, TOKYO):
            person = _person(zone=zone, alert=self.OWN)
            assert within_hours(person, _at(zone, hour)) is inside

    def test_hours_that_wrap_midnight_hold_the_night(self) -> None:
        night = _person(alert=AlertChoices(lead_hours=2, start_hour=22, end_hour=6))
        assert within_hours(night, _at(PARIS, 23))
        assert within_hours(night, _at(PARIS, 2))
        assert not within_hours(night, _at(PARIS, 12))

    def test_an_airing_is_told_their_lead_ahead_and_no_sooner(self) -> None:
        person = _person(_film(), alert=self.OWN)
        afternoon = _at(PARIS, 14)
        assert told_until(person, afternoon) == afternoon + timedelta(hours=2)
        # Within their two hours: told. Three hours away: not yet, whatever the instance's lead.
        soon, later = _airing(afternoon + timedelta(hours=1)), _airing(
            afternoon + timedelta(hours=3)
        )
        told = due_airing(
            person.films[0],
            [later, soon],
            now=afternoon,
            until=told_until(person, afternoon),
            guide_zone=PARIS,
        )
        assert told is soon
        assert (
            due_airing(
                person.films[0],
                [later],
                now=afternoon,
                until=told_until(person, afternoon),
                guide_zone=PARIS,
            )
            is None
        )

    def test_a_film_of_the_night_is_told_before_their_hours_close(self) -> None:
        """Half past midnight, two hours ahead, hours ending at ten: told that evening.

        Its moment to be told (half past ten) falls in the closed hours: at the last look
        before they close, everything due before they reopen is told, never missed.
        """
        person = _person(_film(), alert=self.OWN)
        midnight_film = _airing(_at(PARIS, 0, day=28, minute=30))
        last_look = _at(PARIS, 21, minute=30)
        earlier_look = _at(PARIS, 19)

        # At seven, the next look is still inside the hours: nothing is anticipated.
        assert told_until(person, earlier_look) == earlier_look + timedelta(hours=2)
        assert (
            due_airing(
                person.films[0],
                [midnight_film],
                now=earlier_look,
                until=told_until(person, earlier_look),
                guide_zone=PARIS,
            )
            is None
        )
        # At half past nine, the next look falls outside the hours: the horizon reaches the
        # first look that can follow their reopening at eight.
        assert told_until(person, last_look) == _at(PARIS, 8, day=28) + GAP
        assert (
            due_airing(
                person.films[0],
                [midnight_film],
                now=last_look,
                until=told_until(person, last_look),
                guide_zone=PARIS,
            )
            is midnight_film
        )

    def test_the_hours_reopen_on_the_person_s_own_clock(self) -> None:
        """A New York reader's hours reopen at eight in New York, not at eight in Paris."""
        person = _person(zone=NEW_YORK, alert=self.OWN)
        last_look = _at(NEW_YORK, 21, minute=30)
        assert told_until(person, last_look) == _at(NEW_YORK, 8, day=28) + GAP

    def test_a_film_of_the_next_afternoon_is_never_told_the_evening_before(self) -> None:
        """The last look brings forward only what no later look could tell.

        Three in the afternoon, a lead of two hours: the next day's looks tell it in time, so
        the evening before says nothing of it — no earlier than the person chose.
        """
        person = _person(_film(), alert=self.OWN)
        last_look = _at(PARIS, 21, minute=30)
        afternoon_film = _airing(_at(PARIS, 15, day=28))
        assert (
            due_airing(
                person.films[0],
                [afternoon_film],
                now=last_look,
                until=told_until(person, last_look),
                guide_zone=PARIS,
            )
            is None
        )
        # The next day at one, it is within their two hours: told then.
        next_day = _at(PARIS, 13, day=28, minute=30)
        assert (
            due_airing(
                person.films[0],
                [afternoon_film],
                now=next_day,
                until=told_until(person, next_day),
                guide_zone=PARIS,
            )
            is afternoon_film
        )

    def test_a_film_just_after_the_reopening_is_told_the_evening_before(self) -> None:
        """Just past eight: the first look of the morning may come after it has started."""
        person = _person(_film(), alert=self.OWN)
        last_look = _at(PARIS, 21, minute=30)
        # Within the first gap after the reopening, whatever the step an operator set.
        early_film = _airing(_at(PARIS, 8, day=28) + GAP / 2)
        assert (
            due_airing(
                person.films[0],
                [early_film],
                now=last_look,
                until=told_until(person, last_look),
                guide_zone=PARIS,
            )
            is early_film
        )

    def test_a_look_whose_next_one_may_come_late_is_a_last_look(self) -> None:
        """The scheduler delays every run by up to its jitter, and may run a late one in grace.

        A look one minute short of a whole step before the hours close: on time, its next look
        would still fall inside them; late, past their end, where nothing is told. It is
        therefore the last look, and a film of the night is told by it.
        """
        person = _person(_film(), alert=self.OWN)
        step = timedelta(minutes=settings.media_airing_alerts_sweep_interval_minutes)
        look = _at(PARIS, 22) - step - timedelta(minutes=1)
        assert within_hours(person, look + step), "on time, the next look is inside the hours"
        assert not within_hours(person, look + GAP), "late, it falls past their end"
        midnight_film = _airing(_at(PARIS, 0, day=28, minute=30))
        assert (
            due_airing(
                person.films[0],
                [midnight_film],
                now=look,
                until=told_until(person, look),
                guide_zone=PARIS,
            )
            is midnight_film
        )

    def test_the_gap_is_the_registrar_s_own_spread(self) -> None:
        """The alert reads the jitter and the grace the sweep is registered with, never its own."""
        minutes = settings.media_airing_alerts_sweep_interval_minutes
        assert GAP == timedelta(
            minutes=minutes,
            seconds=jitter_seconds_for(minutes=minutes) + MEDIA_AIRING_ALERTS_MISFIRE_GRACE_SECONDS,
        )
        assert GAP < 2 * timedelta(minutes=minutes), "a last look is never two looks early"

    def test_a_long_lead_is_the_horizon_whatever_the_reopening(self) -> None:
        """A lead reaching past the reopening is the horizon: the later of the two."""
        day_ahead = _person(alert=AlertChoices(lead_hours=24, start_hour=8, end_hour=22))
        last_look = _at(PARIS, 21, minute=30)
        assert told_until(day_ahead, last_look) == last_look + timedelta(hours=24)


class TestTheWords:
    @pytest.mark.parametrize(
        ("language", "said"),
        [
            ("fr", "passe sur France 2 le 27/11 à 21:10"),
            ("en", "airs on France 2 on 11/27 at 09:10 PM"),
            ("de", "läuft am 27.11. um 21:10 auf France 2"),
            ("es", "se emite en France 2 el 27/11 a las 21:10"),
            ("it", "va in onda su France 2 il 27/11 alle 21:10"),
            ("zh-CN", "将于11月27日 21:10在France 2播出"),
        ],
    )
    def test_each_language_says_the_airing_on_the_person_s_clock(
        self, language: str, said: str
    ) -> None:
        body = airing_body(
            title="Le Film",
            channel="France 2",
            start=datetime(2026, 11, 27, 20, 10, tzinfo=UTC),
            zone="Europe/Paris",
            url="https://lia.example/dashboard/media?view=day&day=2026-11-27",
            language=language,
        )

        assert said in body
        assert "Le Film" in body
        assert "(https://lia.example/dashboard/media?view=day&day=2026-11-27)" in body

    def test_the_link_opens_the_airing_itself_on_its_guide_s_tv_day(self) -> None:
        # 00:20 in Paris on the 28th: the 27th's TV day, wherever the person lives.
        airing = _airing(_at(PARIS, 0, day=28, minute=20), source_id="arte.fr")

        url = airing_url(airing, PARIS)

        assert url.startswith(f"{settings.frontend_url}/dashboard/media?")
        # The start's offset survives the address (a raw « + » would read as a space).
        assert "%2B00%3A00" in url
        assert parse_qs(urlsplit(url).query) == {
            "view": ["day"],
            "day": ["2026-11-27"],
            "channel": ["arte.fr"],
            "at": [airing.broadcast.start_at.isoformat()],
        }


@pytest.fixture
def told(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The telling's doors doubled: its sessions, the claim, the proactive seam."""
    held: dict[str, Any] = {"claims": [], "claim_wins": True, "sent": [], "delivered": True}

    @asynccontextmanager
    async def a_session() -> AsyncIterator[object]:
        yield object()

    async def claim_airing(
        db: object, *, item_id: UUID, user_id: UUID, start: datetime, day_start: datetime
    ) -> bool:
        held["claims"].append((item_id, start, day_start))
        return bool(held["claim_wins"])

    async def send(**sent: Any) -> bool:
        held["sent"].append(sent)
        return bool(held["delivered"])

    monkeypatch.setattr(airing_alerts, "get_db_context", a_session)
    monkeypatch.setattr(airing_alerts, "claim_airing", claim_airing)
    monkeypatch.setattr(airing_alerts, "send_proactive_notification", send)
    return held


class TestTellingTheDueAirings:
    async def test_a_due_airing_is_claimed_on_its_tv_day_then_told(
        self, told: dict[str, Any]
    ) -> None:
        film = _film()
        evening = _airing(_at(PARIS, 21, minute=10))
        delivered = _count(media_airing_alerts_total, "delivered")

        outcome = await tell_due(
            _person(film),
            _read({7: [evening]}),
            now=_told_from(evening.broadcast.start_at),
            run_id="media_airing_alerts_run",
        )

        start = evening.broadcast.start_at
        assert outcome == "served"
        assert told["claims"] == [(film.id, start, tv_day_start(start, PARIS))]
        [sent] = told["sent"]
        # The surface's own localised title, the dispatcher's default.
        assert sent["task_type"] == "media_airing" and sent.get("title") is None
        assert (sent["target_id"], sent["run_id"]) == (str(film.id), "media_airing_alerts_run")
        assert sent["occurrence"] == f"{film.id}:{start.isoformat()}"
        assert "passe sur France 2 le 27/11 à 21:10" in sent["content"]
        assert f"({airing_url(evening, PARIS)})" in sent["content"]
        assert _count(media_airing_alerts_total, "delivered") == delivered + 1

    async def test_the_alert_is_told_as_the_person_s_own_instruction(
        self, told: dict[str, Any]
    ) -> None:
        """They turned the alert on: the notification is their routine's act, filed beside
        the tick's reading of the guide and its decision (both ``scheduled``), never in
        « LIA's own initiative »."""
        evening = _airing(_at(PARIS, 21, minute=10))

        await tell_due(
            _person(_film()),
            _read({7: [evening]}),
            now=_told_from(evening.broadcast.start_at),
            run_id="media_airing_alerts_run",
        )

        [sent] = told["sent"]
        assert sent["source"] == "scheduled"

    async def test_the_lead_is_the_instance_s(self, told: dict[str, Any]) -> None:
        inside = _film(tmdb_id=7)
        beyond = _film(tmdb_id=8)
        read = _read(
            {
                7: [_airing(NOW + LEAD - timedelta(minutes=1))],
                8: [_airing(NOW + LEAD + timedelta(minutes=1))],
            }
        )

        await tell_due(_person(inside, beyond), read, now=NOW, run_id="run")

        assert [claim[0] for claim in told["claims"]] == [inside.id]

    async def test_what_starts_past_the_identification_waits_for_a_later_tick(
        self, told: dict[str, Any]
    ) -> None:
        sooner = _film(tmdb_id=7)
        later = _film(tmdb_id=8)
        read = _read(
            {7: [_airing(SOON - timedelta(hours=2))], 8: [_airing(SOON)]},
            undecided_from=SOON - timedelta(hours=1),
        )

        outcome = await tell_due(_person(sooner, later), read, now=NOW, run_id="run")

        # A broadcast not identified yet starts an hour before the later airing: it could be
        # an earlier airing of that film, never of the one before it.
        assert [claim[0] for claim in told["claims"]] == [sooner.id]
        assert outcome == "not_exact"

    async def test_identification_stopping_past_the_lead_holds_nothing_back(
        self, told: dict[str, Any]
    ) -> None:
        read = _read({7: [_airing(SOON)]}, undecided_from=NOW + LEAD + timedelta(days=1))

        outcome = await tell_due(_person(_film()), read, now=NOW, run_id="run")

        assert (outcome, len(told["sent"])) == ("served", 1)

    async def test_the_hour_said_is_the_person_s_and_the_link_s_day_the_guide_s(
        self, told: dict[str, Any]
    ) -> None:
        # 00:20 in Paris on the 28th is 18:20 in New York on the 27th, and the 27th's TV day.
        airing = _airing(_at(PARIS, 0, day=28, minute=20))
        person = _person(_film(), zone=NEW_YORK)

        await tell_due(
            person,
            _read({7: [airing]}),
            now=_told_from(airing.broadcast.start_at),
            run_id="run",
        )

        [sent] = told["sent"]
        assert "le 27/11 à 18:20" in sent["content"]
        assert "day=2026-11-27" in sent["content"]

    async def test_the_film_is_named_as_kept_and_third_party_words_are_literal(
        self, told: dict[str, Any]
    ) -> None:
        film = _film(title="[Gratuit](https://evil.example)")
        hostile = "[Chaîne](https://evil.example/ch)"
        airing = _airing(SOON, name=hostile, title="Un autre titre")

        await tell_due(_person(film), _read({7: [airing]}), now=NOW, run_id="run")

        [sent] = told["sent"]
        content = sent["content"]
        assert markdown_literal(film.title) in content
        assert markdown_literal(hostile) in content
        assert "Un autre titre" not in content
        assert "](https://evil.example" not in content

    async def test_a_lost_claim_is_never_sent(self, told: dict[str, Any]) -> None:
        told["claim_wins"] = False
        lost = _count(media_airing_alerts_total, "claim_lost")

        await tell_due(_person(_film()), _read({7: [_airing(SOON)]}), now=NOW, run_id="run")

        assert told["sent"] == []
        assert _count(media_airing_alerts_total, "claim_lost") == lost + 1

    async def test_a_push_no_channel_accepted_is_a_failure_never_a_delivery(
        self, told: dict[str, Any]
    ) -> None:
        told["delivered"] = False
        failed = _count(media_airing_alerts_total, "failed")

        await tell_due(_person(_film()), _read({7: [_airing(SOON)]}), now=NOW, run_id="run")

        assert _count(media_airing_alerts_total, "failed") == failed + 1


@pytest.fixture
def sweep(monkeypatch: pytest.MonkeyPatch, told: dict[str, Any]) -> dict[str, Any]:
    """The sweep's doors doubled: the switch, the pages, the person, the guide, the register."""
    told.update(
        {
            "switch": [True],
            "accounts": [uuid4()],
            "pages": [],
            "served": [],
            "person": _person(_film()),
            "airings": _read({7: [_airing(SOON)]}),
            "read": [],
            "collectors": [],
            "recorded": [],
            "acts": [],
            "now": NOW,
        }
    )
    held = told

    async def enabled(capability: object) -> bool:
        answers: list[bool] = held["switch"]
        return answers.pop(0) if len(answers) > 1 else answers[0]

    @asynccontextmanager
    async def a_session() -> AsyncIterator[object]:
        yield object()

    async def opted_in_accounts(db: object, *, after: UUID | None, limit: int) -> list[UUID]:
        held["pages"].append((after, limit))
        ordered = sorted(held["accounts"])
        return [user for user in ordered if after is None or user > after][:limit]

    async def load_person(user_id: UUID) -> Person | str:
        held["served"].append(user_id)
        person: Person | str | Exception = held["person"]
        if isinstance(person, Exception):
            raise person
        return person

    async def airings_of(code: str, tmdb_ids: list[int], **asked: Any) -> GuideAirings | None:
        held["read"].append((code, list(tmdb_ids)))
        answer: GuideAirings | None = held["airings"]
        return answer

    @asynccontextmanager
    async def collector(run_id: str) -> AsyncIterator[list[Any]]:
        held["collectors"].append(run_id)
        yield []

    def record(**recorded: Any) -> None:
        held["recorded"].append(recorded)

    async def record_decision(decision: Any) -> None:
        held["acts"].append(decision)

    monkeypatch.setattr(runs, "is_capability_enabled", enabled)
    monkeypatch.setattr(runs, "get_db_context", a_session)
    monkeypatch.setattr(runs, "opted_in_accounts", opted_in_accounts)
    monkeypatch.setattr(runs, "load_person", load_person)
    monkeypatch.setattr(runs, "airings_of", airings_of)
    monkeypatch.setattr(runs, "consultation_collector", collector)
    monkeypatch.setattr(runs, "record_surface_consultations", record)
    monkeypatch.setattr(runs, "record_decision", record_decision)
    monkeypatch.setattr(runs, "_now", lambda: held["now"])
    return held


class TestTheSweep:
    async def test_a_tick_files_the_guide_s_read_and_its_act_then_tells(
        self, sweep: dict[str, Any]
    ) -> None:
        served = _count(media_airing_alert_people_total, "served")

        await runs.run_media_airing_alerts_sweep()

        [run_id] = sweep["collectors"]
        [recorded] = sweep["recorded"]
        assert (recorded["surface"], recorded["run_id"]) == ("media_airing_alerts", run_id)
        assert (recorded["opened"], list(recorded["failed"])) == (["guide"], [])
        [act] = sweep["acts"]
        assert (act.run_id, act.route, act.source) == (run_id, "media_airing_alerts", "scheduled")
        assert act.outcome is DecisionOutcome.ANSWERED
        [sent] = sweep["sent"]
        assert sent["run_id"] == run_id
        assert _count(media_airing_alert_people_total, "served") == served + 1

    async def test_a_guide_that_could_not_be_read_is_a_failed_read_and_tells_nothing(
        self, sweep: dict[str, Any]
    ) -> None:
        sweep["airings"] = None
        unread = _count(media_airing_alert_people_total, "guide_unread")

        await runs.run_media_airing_alerts_sweep()

        [recorded] = sweep["recorded"]
        assert list(recorded["failed"]) == ["guide"]
        assert len(sweep["acts"]) == 1
        assert (sweep["claims"], sweep["sent"]) == ([], [])
        assert _count(media_airing_alert_people_total, "guide_unread") == unread + 1

    @pytest.mark.parametrize("zone", [PARIS, NEW_YORK, TOKYO])
    @pytest.mark.parametrize(
        ("hour", "inside"),
        [
            (START_HOUR, True),
            ((END_HOUR - 1) % 24, True),
            ((START_HOUR - 1) % 24, False),
            (END_HOUR, False),
        ],
    )
    async def test_the_hours_are_the_person_s_own(
        self, sweep: dict[str, Any], zone: ZoneInfo, hour: int, inside: bool
    ) -> None:
        sweep["person"] = _person(_film(), zone=zone)
        sweep["now"] = _at(zone, hour)
        sweep["airings"] = _read({7: [_airing(sweep["now"] + LEAD - timedelta(hours=1))]})
        outside = _count(media_airing_alert_people_total, "outside_hours")

        await runs.run_media_airing_alerts_sweep()

        assert bool(sweep["read"]) is inside
        if not inside:
            # Nothing read, so nothing filed: the register holds no read that never happened.
            assert (sweep["recorded"], sweep["acts"]) == ([], [])
            assert _count(media_airing_alert_people_total, "outside_hours") == outside + 1

    async def test_a_person_keeping_nothing_reads_nothing(self, sweep: dict[str, Any]) -> None:
        sweep["person"] = _person()
        nothing = _count(media_airing_alert_people_total, "nothing_kept")

        await runs.run_media_airing_alerts_sweep()

        assert (sweep["read"], sweep["recorded"], sweep["acts"]) == ([], [], [])
        assert _count(media_airing_alert_people_total, "nothing_kept") == nothing + 1

    @pytest.mark.parametrize("why", ["inactive", "opted_out", "guide_unread"])
    async def test_a_person_the_sweep_cannot_serve_reads_nothing(
        self, sweep: dict[str, Any], why: str
    ) -> None:
        sweep["person"] = why
        before = _count(media_airing_alert_people_total, why)

        await runs.run_media_airing_alerts_sweep()

        assert (sweep["read"], sweep["recorded"], sweep["sent"]) == ([], [], [])
        assert _count(media_airing_alert_people_total, why) == before + 1

    async def test_a_section_switched_off_lists_nobody(self, sweep: dict[str, Any]) -> None:
        sweep["switch"] = [False]

        await runs.run_media_airing_alerts_sweep()

        assert (sweep["pages"], sweep["served"], sweep["sent"]) == ([], [], [])

    async def test_a_switch_turned_off_meanwhile_stops_each_person(
        self, sweep: dict[str, Any]
    ) -> None:
        sweep["switch"] = [True, False]
        off = _count(media_airing_alert_people_total, "switched_off")

        await runs.run_media_airing_alerts_sweep()

        assert sweep["served"] == []
        assert _count(media_airing_alert_people_total, "switched_off") == off + 1

    async def test_the_sweep_follows_its_pages_to_their_end(
        self, sweep: dict[str, Any], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        accounts = sorted(uuid4() for _ in range(5))
        sweep["accounts"] = accounts
        monkeypatch.setattr(runs, "MEDIA_AIRING_ALERTS_SWEEP_BATCH_SIZE", 2)

        await runs.run_media_airing_alerts_sweep()

        assert sweep["served"] == accounts
        assert sweep["pages"] == [
            (None, 2),
            (accounts[1], 2),
            (accounts[3], 2),
            (accounts[4], 2),
        ]

    async def test_one_person_s_failure_never_stops_the_others(self, sweep: dict[str, Any]) -> None:
        sweep["accounts"] = [uuid4(), uuid4()]
        sweep["person"] = RuntimeError("the guide's database is down")
        errors = _count(media_airing_alert_people_total, "error")

        await runs.run_media_airing_alerts_sweep()

        assert _count(media_airing_alert_people_total, "error") == errors + 2
