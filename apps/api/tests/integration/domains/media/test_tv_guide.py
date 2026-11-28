"""The guide as the API reads it, on real PostgreSQL: every view, filter, page and join.

The generation is built by the real refresh from a crafted French guide (Paris is UTC+1
in November), read at 20:30 UTC on Thursday 26 November 2026 — 21:30 in Paris, inside
the French evening's measured window (20:50-21:30).
"""

from __future__ import annotations

import gzip
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.constants import MEDIA_TV_LIST_SYNOPSIS_CHARS
from src.domains.media import tv_guide
from src.domains.media.models import MediaTitleMatch, MediaTvBroadcast, MediaTvChannel
from src.domains.media.schemas import GuideState, TvGuideResponse
from src.domains.media.tv_airings import film_airings, read_airings
from src.domains.media.tv_genres import TvGenre
from src.domains.media.tv_guide import GuideQuery, read_broadcast, read_channels, read_guide
from src.domains.media.tv_ingestion import GuideDownload, RefreshOutcome, refresh_tv_source
from src.domains.media.tv_repository import active_generation
from src.domains.media.tv_windows import TimeSlice
from src.domains.media.views import TvView
from src.domains.shared.text_normalization import normalize_search_text

pytestmark = pytest.mark.integration

NOW = datetime(2026, 11, 26, 20, 30, tzinfo=UTC)
THURSDAY = date(2026, 11, 26)
LONG_PLOT = "Un homme revient dans la ville de son enfance pour " + "comprendre " * 40


def _at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 11, day, hour, minute, tzinfo=UTC)


def _programme(
    channel: str,
    start: datetime,
    stop: datetime,
    title: str,
    label: str,
    *,
    year: int | None = None,
    desc: str | None = None,
    credits: str = "",
) -> str:
    extra = f"<desc>{desc}</desc>" if desc else ""
    extra += f"<date>{year}</date>" if year else ""
    return (
        f'<programme start="{start:%Y%m%d%H%M%S} +0000" stop="{stop:%Y%m%d%H%M%S} +0000" '
        f'channel="{channel}"><title>{title}</title>{extra}<category>{label}</category>'
        f"{credits}</programme>"
    )


GUIDE = [
    _programme("TF1.fr", _at(26, 5), _at(26, 6, 30), "Matin TF1", "Série"),
    _programme("TF1.fr", _at(26, 18), _at(26, 19), "Jeu du soir", "Jeu"),
    _programme("TF1.fr", _at(26, 19), _at(26, 19, 50), "Journal de 20h", "Information"),
    _programme("TF1.fr", _at(26, 19, 50), _at(26, 20, 5), "Météo", "Météo"),
    _programme(
        "TF1.fr",
        _at(26, 20, 5),
        _at(26, 22),
        "Le Grand Film",
        "Film",
        year=2020,
        desc=LONG_PLOT,
        credits="<credits><director>Jane Doe</director><actor>John Roe</actor></credits>",
    ),
    _programme("TF1.fr", _at(26, 22), _at(26, 23, 30), "Documentaire nocturne", "Documentaire"),
    _programme("TF1.fr", _at(26, 23, 30), _at(27, 1), "Nuit blanche", "Série"),
    _programme("TF1.fr", _at(27, 19), _at(27, 19, 50), "Journal de demain", "Information"),
    _programme("France2.fr", _at(26, 19, 40), _at(26, 20, 40), "Magazine du soir", "Magazine"),
    _programme("France2.fr", _at(26, 20, 40), _at(26, 22, 10), "Série policière", "Série"),
    _programme("M6.fr", _at(26, 20), _at(26, 21, 30), "100% Zap_Live", "Divertissement"),
    _programme("M6.fr", _at(26, 21, 30), _at(26, 23), "Film M6", "Film"),
    # A label no genre rule reads (on a day no test views): what the categorized count leaves out.
    _programme("Filler.fr", _at(30, 12), _at(30, 13), "Inclassable", "Zzz inconnu"),
    # Another day, so that the generation holds enough broadcasts to be switched on.
    *(
        _programme(
            "Filler.fr",
            _at(28, 6) + timedelta(minutes=30 * i),
            _at(28, 6) + timedelta(minutes=30 * (i + 1)),
            f"Rediffusion {i}",
            "Série",
        )
        for i in range(60)
    ),
]


def _body() -> bytes:
    channels = "".join(
        f'<channel id="{cid}"><display-name>{name}</display-name></channel>'
        for cid, name in (
            ("TF1.fr", "TF1"),
            ("France2.fr", "France 2"),
            ("M6.fr", "M6"),
            ("Filler.fr", "Filler"),
        )
    )
    xml = f'<?xml version="1.0"?><tv>{channels}{"".join(GUIDE)}</tv>'
    return gzip.compress(xml.encode("utf-8"))


async def _fetch(url: str, headers: Mapping[str, str], max_bytes: int) -> GuideDownload:
    return GuideDownload(200, _body(), '"v1"', None)


@pytest.fixture
async def guide(sessions: AsyncEngine) -> AsyncEngine:
    assert await refresh_tv_source("FR", fetch=_fetch, clock=lambda: NOW) is (
        RefreshOutcome.UPDATED
    )
    async with AsyncSession(sessions) as db:
        db.add_all(
            [
                MediaTitleMatch(
                    language="fr",
                    match_key="2020|le grand film",
                    tmdb_id=123,
                    title="Le Grand Film",
                    release_year=2020,
                    vote_average=7.5,
                    vote_count=900,
                    poster_path="/abc.jpg",
                    checked_at=NOW,
                    created_at=NOW,
                    updated_at=NOW,
                ),
                # A decision « no film matches »: nothing to show.
                MediaTitleMatch(
                    language="fr",
                    match_key="-|film m6",
                    tmdb_id=None,
                    checked_at=NOW,
                    created_at=NOW,
                    updated_at=NOW,
                ),
            ]
        )
        await db.commit()
    return sessions


async def _read(engine: AsyncEngine, query: GuideQuery) -> TvGuideResponse:
    async with AsyncSession(engine) as db:
        return await read_guide(db, query, now=NOW)


def _titles(answer: TvGuideResponse) -> dict[str, list[str]]:
    return {
        schedule.channel.source_id: [broadcast.title for broadcast in schedule.broadcasts]
        for schedule in answer.channels
    }


async def test_live_is_what_airs_now_with_what_follows(guide: AsyncEngine) -> None:
    answer = await _read(guide, GuideQuery(country="FR", view=TvView.LIVE))

    assert answer.state is GuideState.READY
    assert _titles(answer) == {
        "TF1.fr": ["Le Grand Film"],
        "France2.fr": ["Magazine du soir"],
        "M6.fr": ["100% Zap_Live"],
    }
    following = {s.channel.source_id: s.following.title for s in answer.channels if s.following}
    assert following == {
        "TF1.fr": "Documentaire nocturne",
        "France2.fr": "Série policière",
        "M6.fr": "Film M6",
    }
    assert answer.total_channels == 3
    assert answer.genres_available is True
    assert answer.zone == "Europe/Paris"
    assert answer.source is not None and answer.source.name


async def test_prime_is_each_channels_first_long_broadcast_inside_the_window(
    guide: AsyncEngine,
) -> None:
    answer = await _read(guide, GuideQuery(country="FR", view=TvView.PRIME))

    # France 2 starts nothing long inside 20:50-21:30 (20:40, then 21:40): no first part.
    assert _titles(answer) == {"TF1.fr": ["Le Grand Film"], "M6.fr": ["100% Zap_Live"]}
    assert answer.total_channels == 2
    assert answer.day == THURSDAY


async def test_late_is_what_follows_the_first_part_until_one_oclock(guide: AsyncEngine) -> None:
    answer = await _read(guide, GuideQuery(country="FR", view=TvView.LATE))

    assert _titles(answer) == {
        "TF1.fr": ["Documentaire nocturne", "Nuit blanche"],
        # No first part: the second starts where the window ends (21:30).
        "France2.fr": ["Série policière"],
        "M6.fr": ["Film M6"],
    }


async def test_the_day_reads_six_to_six_and_tomorrow_the_next(guide: AsyncEngine) -> None:
    day = await _read(guide, GuideQuery(country="FR", view=TvView.DAY))
    tomorrow = await _read(guide, GuideQuery(country="FR", view=TvView.TOMORROW))

    assert _titles(day)["TF1.fr"] == [
        "Matin TF1",
        "Jeu du soir",
        "Journal de 20h",
        "Météo",
        "Le Grand Film",
        "Documentaire nocturne",
        "Nuit blanche",
    ]
    assert day.total_channels == 3, "a channel with nothing that day is not listed"
    assert _titles(tomorrow) == {"TF1.fr": ["Journal de demain"]}
    assert tomorrow.day == THURSDAY + timedelta(days=1)
    # The guide's last broadcast ends on the 30th: the days a read may ask for, from today.
    assert day.days == [THURSDAY + timedelta(days=n) for n in range(5)]


async def test_the_grid_of_another_day_is_that_day(guide: AsyncEngine) -> None:
    answer = await _read(
        guide, GuideQuery(country="FR", view=TvView.GRID, day=date(2026, 11, 28), limit=50)
    )
    assert list(_titles(answer)) == ["Filler.fr"]
    # The TV day of the 28th ends at 06:00 in Paris on the 29th (05:00 UTC): the 46
    # half hours from 06:00 UTC, not the 60 the filler runs.
    broadcasts = answer.channels[0].broadcasts
    assert len(broadcasts) == 46
    assert broadcasts[-1].title == "Rediffusion 45"
    assert answer.window_end == _at(29, 5)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        (
            GuideQuery(country="FR", view=TvView.DAY, genres=frozenset({TvGenre.MOVIE})),
            {"TF1.fr": ["Le Grand Film"], "M6.fr": ["Film M6"]},
        ),
        (
            GuideQuery(country="FR", view=TvView.DAY, slices=frozenset({TimeSlice.NIGHT})),
            {"TF1.fr": ["Nuit blanche"]},
        ),
        (
            GuideQuery(country="FR", view=TvView.DAY, channels=frozenset({"France2.fr"})),
            {"France2.fr": ["Magazine du soir", "Série policière"]},
        ),
        (
            GuideQuery(country="FR", view=TvView.DAY, search="100%"),
            {"M6.fr": ["100% Zap_Live"]},
        ),
        # A LIKE wildcard is a character like another.
        (GuideQuery(country="FR", view=TvView.DAY, search="%"), {"M6.fr": ["100% Zap_Live"]}),
        (GuideQuery(country="FR", view=TvView.DAY, search="_"), {"M6.fr": ["100% Zap_Live"]}),
        (GuideQuery(country="FR", view=TvView.DAY, search="  MÉTÉO "), {"TF1.fr": ["Météo"]}),
        (GuideQuery(country="FR", view=TvView.DAY, search="nothing like it"), {}),
    ],
)
async def test_filters_narrow_the_day(
    guide: AsyncEngine, query: GuideQuery, expected: dict[str, list[str]]
) -> None:
    answer = await _read(guide, query)
    assert _titles(answer) == expected
    assert answer.total_channels == len(answer.channels)


async def test_pages_are_channels_with_an_exact_total(guide: AsyncEngine) -> None:
    first = await _read(guide, GuideQuery(country="FR", view=TvView.DAY, limit=2))
    second = await _read(guide, GuideQuery(country="FR", view=TvView.DAY, limit=2, offset=2))
    past = await _read(guide, GuideQuery(country="FR", view=TvView.DAY, limit=2, offset=5))

    assert list(_titles(first)) == ["TF1.fr", "France2.fr"]
    assert list(_titles(second)) == ["M6.fr"]
    assert (first.total_channels, second.total_channels, past.total_channels) == (3, 3, 3)
    assert past.channels == []


async def test_a_matched_film_carries_its_tmdb_facts_and_a_proxied_poster(
    guide: AsyncEngine,
) -> None:
    answer = await _read(guide, GuideQuery(country="FR", view=TvView.PRIME))
    tf1 = next(s for s in answer.channels if s.channel.source_id == "TF1.fr")
    film = tf1.broadcasts[0].film
    assert film is not None
    assert (film.tmdb_id, film.year, film.vote_average, film.vote_count) == (123, 2020, 7.5, 900)
    assert film.poster_url == "/api/v1/media/images/tmdb-w342-abc.jpg"

    late = await _read(guide, GuideQuery(country="FR", view=TvView.LATE))
    m6 = next(s for s in late.channels if s.channel.source_id == "M6.fr")
    assert m6.broadcasts[0].film is None, "a « no film matches » decision shows nothing"


async def test_a_list_cuts_the_synopsis_and_the_broadcast_gives_it_whole(
    guide: AsyncEngine,
) -> None:
    answer = await _read(guide, GuideQuery(country="FR", view=TvView.PRIME))
    listed = next(s for s in answer.channels if s.channel.source_id == "TF1.fr").broadcasts[0]
    assert listed.synopsis_cut is True
    assert listed.synopsis is not None and listed.synopsis.endswith("…")
    assert len(listed.synopsis) <= MEDIA_TV_LIST_SYNOPSIS_CHARS + 1

    async with AsyncSession(guide) as db:
        whole = await read_broadcast(db, "FR", "TF1.fr", _at(26, 20, 5))
        missing = await read_broadcast(db, "FR", "TF1.fr", _at(26, 20, 6))
    assert whole is not None and missing is None
    assert whole.description == LONG_PLOT.strip()
    assert whole.credits == {"director": ["Jane Doe"], "actor": ["John Roe"]}
    assert whole.channel.name == "TF1"
    # The language its guide writes in, as the page compares it: ISO 639-1 (lot H).
    assert whole.language == "fr"


async def test_the_channels_are_listed_in_their_guide_order(guide: AsyncEngine) -> None:
    async with AsyncSession(guide) as db:
        answer = await read_channels(db, "fr")
    assert [channel.source_id for channel in answer.channels] == [
        "TF1.fr",
        "France2.fr",
        "M6.fr",
        "Filler.fr",
    ]
    assert answer.state is GuideState.READY
    assert answer.zone == "Europe/Paris"


async def test_a_guide_not_built_yet_is_being_prepared_and_an_unknown_one_unavailable(
    sessions: AsyncEngine,
) -> None:
    async with AsyncSession(sessions) as db:
        preparing = await read_guide(db, GuideQuery(country="DE", view=TvView.LIVE), now=NOW)
        unknown = await read_guide(db, GuideQuery(country="ZZ", view=TvView.LIVE), now=NOW)
    assert (preparing.state, preparing.total_channels) == (GuideState.PREPARING, 0)
    assert preparing.source is not None
    assert (unknown.state, unknown.source) == (GuideState.UNAVAILABLE, None)
    assert preparing.days == unknown.days == []


async def _other_fetch(url: str, headers: Mapping[str, str], max_bytes: int) -> GuideDownload:
    """The next refresh: the same channels, every title changed."""
    body = gzip.decompress(_body()).decode("utf-8").replace("<title>", "<title>Nouveau ")
    return GuideDownload(200, gzip.compress(body.encode("utf-8")), '"v2"', None)


async def test_a_read_sees_the_generation_it_began_on_whole(
    guide: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A refresh switching the generation between the page and the schedules changes
    nothing in the answer: one snapshot, the old generation whole."""
    real_page = tv_guide._channel_page

    async def page_then_switch(
        db: AsyncSession, where: Sequence[ColumnElement[bool]], query: GuideQuery
    ) -> tuple[list[MediaTvChannel], int]:
        page = await real_page(db, where, query)
        assert await refresh_tv_source("FR", fetch=_other_fetch, clock=lambda: NOW) is (
            RefreshOutcome.UPDATED
        )
        return page

    monkeypatch.setattr(tv_guide, "_channel_page", page_then_switch)
    async with tv_guide.guide_snapshot() as db:
        answer = await read_guide(db, GuideQuery(country="FR", view=TvView.PRIME), now=NOW)
    assert _titles(answer) == {"TF1.fr": ["Le Grand Film"], "M6.fr": ["100% Zap_Live"]}

    # The next read reads the new generation.
    monkeypatch.setattr(tv_guide, "_channel_page", real_page)
    async with tv_guide.guide_snapshot() as db:
        after = await read_guide(db, GuideQuery(country="FR", view=TvView.PRIME), now=NOW)
    assert _titles(after) == {
        "TF1.fr": ["Nouveau Le Grand Film"],
        "M6.fr": ["Nouveau 100% Zap_Live"],
    }


async def test_the_categorized_count_is_what_the_guide_carries(guide: AsyncEngine) -> None:
    async with AsyncSession(guide) as db:
        generation = await active_generation(db, "FR")
        assert generation is not None
        carried = await db.scalar(
            select(func.count())
            .select_from(MediaTvBroadcast)
            .where(
                MediaTvBroadcast.generation_id == generation.id,
                MediaTvBroadcast.genre != TvGenre.OTHER,
            )
        )
    assert generation.categorized_count == carried
    assert 0 < generation.categorized_count < generation.broadcast_count


async def test_a_guide_that_gives_no_categories_hides_its_genre_filter(
    sessions: AsyncEngine,
) -> None:
    programmes = "".join(
        f'<programme start="{_at(26, 6) + timedelta(minutes=30 * i):%Y%m%d%H%M%S} +0000" '
        f'stop="{_at(26, 6) + timedelta(minutes=30 * (i + 1)):%Y%m%d%H%M%S} +0000" '
        f'channel="La1.es"><title>Programa {i}</title></programme>'
        for i in range(60)
    )
    xml = f'<tv><channel id="La1.es"><display-name>La 1</display-name></channel>{programmes}</tv>'

    async def fetch(url: str, headers: Mapping[str, str], max_bytes: int) -> GuideDownload:
        return GuideDownload(200, gzip.compress(xml.encode("utf-8")), None, None)

    assert await refresh_tv_source("ES", fetch=fetch, clock=lambda: NOW) is RefreshOutcome.UPDATED
    async with AsyncSession(sessions) as db:
        answer = await read_guide(db, GuideQuery(country="ES", view=TvView.DAY), now=NOW)
    assert answer.state is GuideState.READY and answer.total_channels == 1
    assert answer.genres_available is False


async def test_an_evening_is_selected_once_per_generation(guide: AsyncEngine) -> None:
    first = await _read(guide, GuideQuery(country="FR", view=TvView.LATE))
    async with AsyncSession(guide) as db:
        generation = await active_generation(db, "FR")
    assert generation is not None
    key = (generation.id, TvView.LATE, THURSDAY, frozenset[str]())
    assert key in tv_guide._EVENINGS
    second = await _read(guide, GuideQuery(country="FR", view=TvView.LATE, limit=1, offset=1))
    assert _titles(second) == {"France2.fr": ["Série policière"]}
    assert second.total_channels == first.total_channels == 3


async def _coverage_end(engine: AsyncEngine) -> datetime:
    async with AsyncSession(engine) as db:
        generation = await active_generation(db, "FR")
    assert generation is not None and generation.coverage_end is not None
    return generation.coverage_end


async def _another_airing(engine: AsyncEngine) -> None:
    """« Le Grand Film » again, tomorrow on France 2: a second airing of the same film."""
    async with AsyncSession(engine) as db:
        generation = await active_generation(db, "FR")
        assert generation is not None
        france2 = await db.scalar(
            select(MediaTvChannel).where(
                MediaTvChannel.generation_id == generation.id,
                MediaTvChannel.source_id == "France2.fr",
            )
        )
        assert france2 is not None
        db.add(
            MediaTvBroadcast(
                generation_id=generation.id,
                channel_id=france2.id,
                start_at=_at(27, 20, 50),
                stop_at=_at(27, 22, 40),
                title="Le Grand Film",
                genre=TvGenre.MOVIE,
                title_folded=normalize_search_text("Le Grand Film"),
                search_folded=normalize_search_text("Le Grand Film"),
                match_key="2020|le grand film",
            )
        )
        await db.commit()


async def test_where_to_see_a_film_is_its_upcoming_broadcasts_in_start_order(
    guide: AsyncEngine,
) -> None:
    await _another_airing(guide)

    async with AsyncSession(guide) as db:
        found = await read_airings(db, "FR", [123, 999], now=NOW)
        first_only = await read_airings(db, "FR", [123], now=NOW, limit=1)
        after_both = await read_airings(db, "FR", [123], now=_at(28, 0))

    assert found is not None and first_only is not None and after_both is not None
    # Still airing at NOW counts as upcoming; a film no broadcast is matched to is absent.
    assert list(found.films) == [123]
    assert [
        (airing.channel.source_id, airing.broadcast.start_at) for airing in found.films[123].airings
    ] == [("TF1.fr", _at(26, 20, 5)), ("France2.fr", _at(27, 20, 50))]
    assert found.films[123].total == 2
    assert found.films[123].airings[0].broadcast.film is not None
    # Every film-like broadcast is identified: a film not found airs nowhere, exactly, until
    # the guide's days end, which the read says.
    assert found.exact is True
    assert film_airings(found, 999) is not None and film_airings(found, 999).total == 0
    assert found.covered_until == await _coverage_end(guide)
    # The cut keeps the first airing, the total stays exact (ADR-185).
    assert (len(first_only.films[123].airings), first_only.films[123].total) == (1, 2)
    assert after_both.films == {}


async def test_a_country_with_no_guide_says_it_was_not_read(sessions: AsyncEngine) -> None:
    # « Not known », never « it airs nowhere » (ADR-292).
    async with AsyncSession(sessions) as db:
        assert await read_airings(db, "FR", [123], now=NOW) is None
        assert await read_airings(db, "FR", [], now=NOW) is None
        assert await read_airings(db, "ZZ", [123], now=NOW) is None


async def test_a_guide_whose_days_have_ended_was_not_read(guide: AsyncEngine) -> None:
    # Past its coverage, a guide says nothing of what airs: « not known », never « nowhere ».
    after = await _coverage_end(guide) + timedelta(minutes=1)
    async with AsyncSession(guide) as db:
        assert await read_airings(db, "FR", [123], now=after) is None


async def _pending_film(engine: AsyncEngine) -> None:
    """A film tonight on M6 whose title the matching pass has not decided yet."""
    async with AsyncSession(engine) as db:
        generation = await active_generation(db, "FR")
        assert generation is not None
        m6 = await db.scalar(
            select(MediaTvChannel).where(
                MediaTvChannel.generation_id == generation.id,
                MediaTvChannel.source_id == "M6.fr",
            )
        )
        assert m6 is not None
        db.add(
            MediaTvBroadcast(
                generation_id=generation.id,
                channel_id=m6.id,
                start_at=_at(27, 21),
                stop_at=_at(27, 23),
                title="Un film nouveau",
                genre=TvGenre.MOVIE,
                title_folded=normalize_search_text("Un film nouveau"),
                search_folded=normalize_search_text("Un film nouveau"),
                match_key="2024|un film nouveau",
            )
        )
        await db.commit()


async def test_a_film_awaiting_its_identification_makes_no_count_exact(
    guide: AsyncEngine,
) -> None:
    await _pending_film(guide)

    async with AsyncSession(guide) as db:
        read = await read_airings(db, "FR", [123, 999], now=NOW)

    assert read is not None and read.exact is False
    # What was found is said, its count is not; a film not found is not known.
    known = film_airings(read, 123)
    assert known is not None and known.airings and known.total is None
    assert film_airings(read, 999) is None

    # Once the pass decides the title (here: no film), the counts are exact again.
    async with AsyncSession(guide) as db:
        db.add(
            MediaTitleMatch(
                language="fr",
                match_key="2024|un film nouveau",
                tmdb_id=None,
                checked_at=NOW,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await db.commit()
        again = await read_airings(db, "FR", [123], now=NOW)
    assert again is not None and again.exact is True
    assert again.films[123].total == 1
