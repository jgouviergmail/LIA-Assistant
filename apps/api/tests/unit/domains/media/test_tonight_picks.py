"""Tonight's picks, one implementation (Media, lot I): read by the AI and by the home card.

What must hold: the picks are deterministic — tonight's prime time on the favourite channels
when one of them airs something, else on the guide's main ones; a matched film's rating first
(only past the cinema's minimum of votes), then the guide's channel order, ties broken the same
way every time; a pick already over is no pick; the best-rated film showing is the cinema's
pick, « could not look » said apart from « nothing showing » and from « not served here »;
« tonight » is the evening under way or ahead (past 01:00, the next one), in the country, whatever
the guide's state; a guide that does not cover the evening never says it holds nothing; the kept
films' airings in start order, a count claimed only where every broadcast was identified.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest

from src.core.constants import (
    MEDIA_AIRINGS_MAX,
    MEDIA_TONIGHT_BROADCASTS,
    MEDIA_TONIGHT_KEPT_SHOWN,
    MEDIA_TV_GUIDE_CHANNELS_PAGE_MAX,
)
from src.domains.connectors.clients.tmdb_client import TmdbError
from src.domains.media.cinema_service import CinemaUnavailable
from src.domains.media.schemas import GuideState, TvAiringResponse
from src.domains.media.tonight import (
    KeptTonight,
    candidates_of,
    kept_tonight,
    rank_tonight,
    read_tonight,
)
from src.domains.media.tv_airings import FilmAirings, GuideAirings
from src.domains.media.views import TvView
from tests.unit.domains.media.tonight_doubles import (
    ARTE,
    DAY,
    ENOUGH,
    F2,
    LOCAL,
    NOW,
    PARIS,
    TF1,
    broadcast,
    channel,
    guide,
    install_tonight_reads,
    listing,
)

pytestmark = pytest.mark.unit


class TestTheRanking:
    def test_a_rated_film_comes_first_then_the_guide_s_channel_order(self) -> None:
        read = guide(
            [
                (TF1, [broadcast("tf1.fr", title="Show")]),
                (F2, [broadcast("france2.fr", title="Film B", rating=6.1, votes=ENOUGH)]),
                (ARTE, [broadcast("arte.fr", title="Film A", rating=7.9, votes=ENOUGH)]),
            ]
        )

        picks = rank_tonight(candidates_of(read, main_only=False), now=NOW)

        assert [pick.broadcast.title for pick in picks] == ["Film A", "Film B", "Show"]

    def test_a_rating_too_few_people_gave_counts_for_nothing(self) -> None:
        read = guide(
            [
                (TF1, [broadcast("tf1.fr", title="Show")]),
                (F2, [broadcast("france2.fr", title="Barely", rating=9.9, votes=ENOUGH - 1)]),
            ]
        )

        picks = rank_tonight(candidates_of(read, main_only=False), now=NOW)

        assert [pick.broadcast.title for pick in picks] == ["Show", "Barely"]

    def test_a_tie_falls_to_the_guide_s_own_channel_order_never_the_alphabet(self) -> None:
        # TF1 first in the guide's read, though « france2.fr » sorts before « tf1.fr »: equal
        # credible ratings at the same hour, so only the guide's order can decide.
        rows = [
            (TF1, [broadcast("tf1.fr", title="Same", rating=7.0, votes=ENOUGH)]),
            (F2, [broadcast("france2.fr", title="Same too", rating=7.0, votes=ENOUGH)]),
        ]
        candidates = candidates_of(guide(rows), main_only=False)

        first = rank_tonight(candidates, now=NOW)
        # Handed over in another order, the candidates keep their place in the guide.
        reversed_ = rank_tonight(list(reversed(candidates)), now=NOW)

        assert [p.channel.source_id for p in first] == ["tf1.fr", "france2.fr"]
        assert [p.channel.source_id for p in reversed_] == ["tf1.fr", "france2.fr"]

    def test_a_pick_already_over_is_no_pick_and_three_at_most_are_kept(self) -> None:
        over = broadcast("tf1.fr", title="Over", starts=12)
        rows = [(TF1, [over])] + [
            (channel(f"c{i}.fr", i + 10), [broadcast(f"c{i}.fr", title=f"Show {i}")])
            for i in range(5)
        ]

        picks = rank_tonight(candidates_of(guide(rows), main_only=False), now=NOW)

        assert len(picks) == MEDIA_TONIGHT_BROADCASTS
        assert "Over" not in [pick.broadcast.title for pick in picks]

    def test_the_main_channels_are_those_the_guide_ranks(self) -> None:
        read = guide([(TF1, [broadcast("tf1.fr")]), (LOCAL, [broadcast("local.fr", title="L")])])

        main = candidates_of(read, main_only=True)
        unranked = candidates_of(guide([(LOCAL, [broadcast("local.fr")])]), main_only=True)

        assert [c.channel.source_id for c in main] == ["tf1.fr"]
        # A guide that ranks no channel: every channel of the read is a main one.
        assert [c.channel.source_id for c in unranked] == ["local.fr"]


@pytest.fixture
def reads(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    return install_tonight_reads(monkeypatch)


async def _read(favorites: tuple[str, ...] = (), *, now: datetime = NOW) -> Any:
    return await read_tonight(code="FR", zone=PARIS, favorites=favorites, language="fr", now=now)


class TestReadTonight:
    async def test_the_favourite_channels_come_first_when_one_airs_something(
        self, reads: dict[str, Any]
    ) -> None:
        reads["favorites"] = guide([(ARTE, [broadcast("arte.fr", title="Mine")])])

        picks = await _read(("arte.fr",))

        assert picks.pool == "favorites"
        assert [c.broadcast.title for c in picks.broadcasts] == ["Mine"]
        # One read: tonight's prime view of the country, naming the person's channels, on the
        # largest page a read may ask for (a favourite past the default page is still read).
        [query] = reads["queries"]
        assert query.channels == frozenset({"arte.fr"})
        assert (query.country, query.view, query.day) == ("FR", TvView.PRIME, DAY)
        assert query.limit == MEDIA_TV_GUIDE_CHANNELS_PAGE_MAX

    async def test_favourites_airing_nothing_fall_back_to_the_main_channels(
        self, reads: dict[str, Any]
    ) -> None:
        picks = await _read(("arte.fr",))

        assert picks.pool == "main"
        assert [c.broadcast.title for c in picks.broadcasts] == ["Show"]
        assert [query.channels for query in reads["queries"]] == [
            frozenset({"arte.fr"}),
            frozenset(),
        ]

    async def test_the_cinema_s_best_rated_film_comes_with_its_genres_names(
        self, reads: dict[str, Any]
    ) -> None:
        picks = await _read()

        assert picks.cinema_state == "used"
        assert picks.film is not None and picks.film.tmdb_id == 9
        assert picks.film_genres == ["Drame"]

    async def test_a_cinema_showing_nothing_is_empty_never_unavailable(
        self, reads: dict[str, Any]
    ) -> None:
        reads["cinema"] = listing()

        picks = await _read()

        assert (picks.cinema_state, picks.film, picks.film_genres) == ("empty", None, [])

    async def test_a_cinema_tmdb_cannot_read_is_unavailable_and_the_tv_picks_stand(
        self, reads: dict[str, Any]
    ) -> None:
        reads["cinema"] = TmdbError("down", 503)

        picks = await _read()

        assert (picks.cinema_state, picks.film) == ("unavailable", None)
        assert [c.broadcast.title for c in picks.broadcasts] == ["Show"]

    async def test_a_cinema_the_instance_does_not_serve_is_disabled_never_a_failure(
        self, reads: dict[str, Any]
    ) -> None:
        # The administrator's switch off, or no key: nothing was opened (ADR-292).
        reads["cinema"] = CinemaUnavailable("no_key")

        picks = await _read()

        assert (picks.cinema_state, picks.film) == ("disabled", None)
        assert [c.broadcast.title for c in picks.broadcasts] == ["Show"]

    async def test_genres_tmdb_cannot_name_leave_the_film_without_them(
        self, reads: dict[str, Any]
    ) -> None:
        reads["genres"] = CinemaUnavailable("no_key")

        picks = await _read()

        assert picks.film is not None and picks.film_genres == []

    async def test_the_tv_day_is_the_country_s_whatever_the_guide_s_state(
        self, reads: dict[str, Any]
    ) -> None:
        # A guide not read dates itself in UTC (``tv_guide._empty``): never tonight's day.
        reads["main"] = guide([], state=GuideState.PREPARING, day=date(2026, 11, 28), days=())

        picks = await _read()

        assert picks.guide_state is GuideState.PREPARING
        assert (picks.broadcasts, picks.pool) == ([], None)
        # Seven in the evening in Paris on the 27th: that TV day, never the guide's.
        assert picks.tv_day == date(2026, 11, 27)
        assert (picks.country, picks.zone) == ("FR", PARIS)

    async def test_past_one_in_the_morning_tonight_is_the_evening_ahead(
        self, reads: dict[str, Any]
    ) -> None:
        # 05:30 in Paris on the 28th: still the 27th's TV day, whose evening ended at 01:00.
        early = datetime(2026, 11, 28, 4, 30, tzinfo=UTC)
        reads["main"] = guide(
            [(TF1, [broadcast("tf1.fr", title="Ahead", day=28)])],
            day=date(2026, 11, 28),
            days=(date(2026, 11, 27), date(2026, 11, 28), date(2026, 11, 29)),
        )

        picks = await _read(now=early)

        assert picks.tv_day == date(2026, 11, 28)
        assert [query.day for query in reads["queries"]] == [date(2026, 11, 28)]
        assert [c.broadcast.title for c in picks.broadcasts] == ["Ahead"]

    async def test_just_before_one_tonight_is_still_the_evening_under_way(
        self, reads: dict[str, Any]
    ) -> None:
        # 00:59 in Paris on the 28th: the 27th's evening has a minute left.
        late = datetime(2026, 11, 27, 23, 59, tzinfo=UTC)

        picks = await _read(now=late)

        assert picks.tv_day == date(2026, 11, 27)

    async def test_a_guide_that_does_not_cover_the_evening_never_says_nothing_is_left(
        self, reads: dict[str, Any]
    ) -> None:
        # A source failing for days: its last generation ends during tonight.
        reads["main"] = guide([], days=(DAY,))

        picks = await _read()

        assert picks.guide_state is GuideState.UNAVAILABLE
        assert (picks.broadcasts, picks.pool) == ([], None)

    async def test_a_guide_covering_the_evening_whole_may_say_nothing_is_left(
        self, reads: dict[str, Any]
    ) -> None:
        reads["main"] = guide([])

        picks = await _read()

        assert (picks.guide_state, picks.broadcasts) == (GuideState.READY, [])

    async def test_picks_found_in_a_guide_ending_tonight_are_shown(
        self, reads: dict[str, Any]
    ) -> None:
        reads["main"] = guide([(TF1, [broadcast("tf1.fr", title="Show")])], days=(DAY,))

        picks = await _read()

        assert picks.guide_state is GuideState.READY
        assert [c.broadcast.title for c in picks.broadcasts] == ["Show"]


def _airing(source_id: str, *, starts: int, day: int = 27, hours: int = 2) -> TvAiringResponse:
    return TvAiringResponse(
        channel=channel(source_id, 1),
        broadcast=broadcast(
            source_id, title=f"On {source_id}", starts=starts, day=day, hours=hours
        ),
    )


def _airings_read(
    films: dict[int, list[TvAiringResponse]],
    *,
    undecided_from: datetime | None = None,
    covered_until: datetime = datetime(2026, 11, 30, tzinfo=UTC),
) -> GuideAirings:
    return GuideAirings(
        films={
            tmdb_id: FilmAirings(airings=list(rows), total=len(rows))
            for tmdb_id, rows in films.items()
        },
        covered_until=covered_until,
        undecided_from=undecided_from,
    )


#: Tonight's evening in Paris: 18:00 on the 27th to 01:00 on the 28th, as UTC instants.
EVENING_START = datetime(2026, 11, 27, 17, 0, tzinfo=UTC)
EVENING_END = datetime(2026, 11, 28, 0, 0, tzinfo=UTC)


class TestKeptTonight:
    """The person's kept films airing tonight: the guide's own evening, each absence honest."""

    def test_a_person_keeping_no_film_has_nothing_to_look_for(self) -> None:
        assert kept_tonight(_airings_read({}), kept=False, zone=PARIS, now=NOW) == KeptTonight(
            "nothing_kept"
        )

    def test_a_guide_not_read_is_unavailable_never_empty(self) -> None:
        kept = kept_tonight(None, kept=True, zone=PARIS, now=NOW)

        assert (kept.state, kept.airings, kept.exact) == ("unavailable", [], False)

    def test_tonight_is_the_guide_s_evening_in_start_order_an_airing_still_on_included(
        self,
    ) -> None:
        still_on = _airing("m6.fr", starts=17, hours=3)  # 18:10 in Paris, until 21:10
        later = _airing("arte.fr", starts=22)  # 23:10 in Paris
        first = _airing("tf1.fr", starts=20)  # 21:10 in Paris
        afternoon = _airing("c8.fr", starts=14)  # 15:10-17:10 in Paris: before the evening
        tomorrow = _airing("tf1.fr", starts=20, day=28)
        next_afternoon = _airing("f5.fr", starts=13, day=28)

        # Read film by film, the latest first: only the start order can put them right.
        kept = kept_tonight(
            _airings_read({1: [later], 2: [first, tomorrow], 3: [afternoon, still_on]}),
            kept=True,
            zone=PARIS,
            now=NOW,
        )
        another = kept_tonight(_airings_read({4: [next_afternoon]}), kept=True, zone=PARIS, now=NOW)

        assert kept.state == "used"
        assert [a.channel.source_id for a in kept.airings] == ["m6.fr", "tf1.fr", "arte.fr"]
        assert (kept.found, kept.exact) == (3, True)
        assert another.state == "empty"

    def test_an_evening_airing_already_over_is_no_longer_tonight_s(self) -> None:
        # Half past eleven in Paris: the 19:10-21:10 airing ended, the 22:10 one is on.
        late = datetime(2026, 11, 27, 22, 30, tzinfo=UTC)
        ended = _airing("tf1.fr", starts=18)
        on = _airing("arte.fr", starts=21)

        kept = kept_tonight(_airings_read({1: [ended, on]}), kept=True, zone=PARIS, now=late)

        assert [a.channel.source_id for a in kept.airings] == ["arte.fr"]
        assert kept.found == 1

    def test_past_one_in_the_morning_tonight_is_the_evening_ahead(self) -> None:
        # 05:30 in Paris on the 28th: the 27th's evening is over, the 28th's is ahead.
        early = datetime(2026, 11, 28, 4, 30, tzinfo=UTC)
        ahead = _airing("france2.fr", starts=20, day=28)  # 21:10 in Paris on the 28th

        kept = kept_tonight(_airings_read({1: [ahead]}), kept=True, zone=PARIS, now=early)

        assert kept.state == "used"
        assert [a.broadcast.start_at for a in kept.airings] == [ahead.broadcast.start_at]

    def test_the_first_ones_are_shown_with_the_exact_count(self) -> None:
        rows = [_airing(f"c{i}.fr", starts=19 + i % 4) for i in range(MEDIA_TONIGHT_KEPT_SHOWN + 2)]

        kept = kept_tonight(_airings_read({1: rows}), kept=True, zone=PARIS, now=NOW)

        assert len(kept.airings) == MEDIA_TONIGHT_KEPT_SHOWN
        assert (kept.found, kept.exact) == (MEDIA_TONIGHT_KEPT_SHOWN + 2, True)

    def test_a_guide_identifying_tonight_says_what_it_found_and_claims_no_count(self) -> None:
        undecided = EVENING_START + timedelta(hours=2)
        rows = [_airing(f"c{i}.fr", starts=19) for i in range(MEDIA_TONIGHT_KEPT_SHOWN + 1)]
        found = kept_tonight(
            _airings_read({1: rows}, undecided_from=undecided),
            kept=True,
            zone=PARIS,
            now=NOW,
        )
        nothing = kept_tonight(
            _airings_read({}, undecided_from=undecided), kept=True, zone=PARIS, now=NOW
        )

        # What it found is said as « at least »: the cut stays stated (ADR-185).
        assert (found.state, len(found.airings)) == ("used", MEDIA_TONIGHT_KEPT_SHOWN)
        assert (found.found, found.exact) == (MEDIA_TONIGHT_KEPT_SHOWN + 1, False)
        # A broadcast of the evening is not identified yet: absence is never claimed.
        assert (nothing.state, nothing.exact) == ("unavailable", False)

    def test_broadcasts_undecided_past_tonight_leave_tonight_exact(self) -> None:
        # A refresh just lengthened the guide: its last days are being identified.
        kept = kept_tonight(
            _airings_read({}, undecided_from=EVENING_END + timedelta(days=2)),
            kept=True,
            zone=PARIS,
            now=NOW,
        )

        assert (kept.state, kept.exact) == ("empty", True)

    def test_an_exact_guide_with_nothing_tonight_is_empty(self) -> None:
        kept = kept_tonight(
            _airings_read({1: [_airing("tf1.fr", starts=20, day=28)]}),
            kept=True,
            zone=PARIS,
            now=NOW,
        )

        assert (kept.state, kept.airings, kept.found, kept.exact) == ("empty", [], 0, True)

    def test_a_film_whose_read_was_cut_before_tonight_ends_claims_no_count(self) -> None:
        rows = [_airing(f"c{i}.fr", starts=19) for i in range(MEDIA_AIRINGS_MAX)]

        kept = kept_tonight(_airings_read({1: rows}), kept=True, zone=PARIS, now=NOW)

        assert kept.state == "used" and kept.exact is False

    def test_a_coverage_ending_before_tonight_does_claim_no_absence(self) -> None:
        kept = kept_tonight(
            _airings_read({}, covered_until=datetime(2026, 11, 27, 21, 0, tzinfo=UTC)),
            kept=True,
            zone=PARIS,
            now=NOW,
        )

        assert (kept.state, kept.exact) == ("unavailable", False)
