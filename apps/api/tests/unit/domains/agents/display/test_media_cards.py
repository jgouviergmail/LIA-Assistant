"""The Media cards draw what the tools supplied, in the reader's language, and nothing else.

Each case is built by the real producers (``agents/media/payloads.py``), filed as a
registry item, round-tripped through JSON as an answer stores it, then drawn by the
response node's own entry (``generate_html_for_registry``): what a fixture shows is
what a person sees (HTML_CARDS.md › Regression strategy).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from src.core.i18n_media_cards import media_card_label
from src.domains.agents.display.components.media_facts import (
    calendar_day_text,
    count_text,
    long_day_text,
    runtime_text,
)
from src.domains.agents.media.payloads import (
    airing_payload,
    broadcast_item,
    broadcast_payload,
    film_detail_payload,
    film_item,
    film_payload,
    following_payload,
    watchlist_film_payload,
)
from src.domains.agents.nodes.response_node import generate_html_for_registry
from src.domains.media.schemas import (
    CinemaFilmDetailResponse,
    CinemaFilmResponse,
    CinemaPersonResponse,
    CinemaTrailerResponse,
    SourceAttribution,
    TvAiringResponse,
    TvBroadcastBriefResponse,
    TvBroadcastResponse,
    TvChannelResponse,
    TvFilmMatchResponse,
    WatchlistItemResponse,
)
from src.domains.media.tv_genres import TvGenre

pytestmark = pytest.mark.unit

LANGUAGES = ["en", "fr", "de", "es", "it", "zh-CN"]
GUIDE_ZONE = ZoneInfo("Europe/Paris")
#: The answer was read at 20:30 in Paris, while the broadcast was on air.
READ_AT = datetime(2026, 11, 27, 19, 30, tzinfo=UTC)
PUBLISHER = SourceAttribution(name="Guide public", url="https://guide.example.test/")


def _broadcast(**values: Any) -> TvBroadcastResponse:
    fields: dict[str, Any] = {
        "channel_id": "france2.fr",
        "start_at": datetime(2026, 11, 27, 20, 10, tzinfo=UTC),
        "stop_at": datetime(2026, 11, 27, 21, 45, tzinfo=UTC),
        "title": "Le Bureau des légendes",
        "subtitle": "Le Chemin",
        "synopsis": "Malotru revient à Paris.",
        "genre": TvGenre.SERIES,
        "image_url": "/api/v1/media/images/guide-still",
        "season": 2,
        "episode": 5,
        "year": 2016,
        "is_new": True,
        "has_subtitles": True,
        "age_rating": 12,
        "film": None,
    }
    fields.update(values)
    return TvBroadcastResponse(**fields)


def _card(item: Any, language: str, *, timezone: str = "Europe/Paris") -> str:
    stored = item.model_dump(mode="json")
    return generate_html_for_registry(
        {item.id: stored}, user_language=language, user_timezone=timezone
    )


def _broadcast_card(language: str, **values: Any) -> str:
    payload = broadcast_payload(
        _broadcast(**values), channel="France 2", zone=GUIDE_ZONE, now=READ_AT, source=PUBLISHER
    )
    return _card(broadcast_item(payload, "get_tv_guide_tool"), language)


class TestABroadcast:
    @pytest.mark.parametrize("language", LANGUAGES)
    def test_its_card_reads_the_guide_s_facts_in_the_reader_s_language(self, language: str) -> None:
        markup = _broadcast_card(language)

        assert 'data-card-version="2"' in markup
        assert 'class="lia-card lia-broadcast' in markup
        for fact in ("Le Bureau des légendes", "Le Chemin", "France 2", "2016"):
            assert fact in markup
        assert media_card_label("genre_series", language) in markup
        assert media_card_label("season_episode", language, season=2, episode=5) in markup
        assert media_card_label("broadcast_new", language) in markup
        assert media_card_label("broadcast_subtitles", language) in markup
        assert media_card_label("broadcast_age", language, age=12) in markup
        assert calendar_day_text("2026-11-27", language) in markup
        assert runtime_text(95, language) in markup
        assert 'src="/api/v1/media/images/guide-still"' in markup
        assert 'class="lia-broadcast__image"' in markup
        publisher = media_card_label("broadcast_source", language, name="\0").split("\0")
        assert publisher[0] in markup and "Guide public" in markup
        assert "<script" not in markup

    def test_its_hours_are_the_guide_s_whatever_the_reader_s_zone(self) -> None:
        payload = broadcast_payload(_broadcast(), channel="France 2", zone=GUIDE_ZONE, now=READ_AT)
        item = broadcast_item(payload, "get_tv_guide_tool")

        markup = _card(item, "fr", timezone="America/Toronto")

        assert '<time datetime="2026-11-27T20:10:00+00:00">21:10</time>' in markup
        assert '<time datetime="2026-11-27T21:45:00+00:00">22:45</time>' in markup

    def test_an_english_reader_reads_the_guide_s_hours_as_english_writes_them(self) -> None:
        markup = _broadcast_card("en")

        assert '<time datetime="2026-11-27T20:10:00+00:00">9:10 PM</time>' in markup
        assert '<time datetime="2026-11-27T21:45:00+00:00">10:45 PM</time>' in markup

    def test_a_stored_card_says_the_same_whenever_it_was_read(self) -> None:
        """Read while it aired or the day after, the card is the same bytes: nothing on
        it (« on air », « 20 minutes left », a progress) depends on when it was read."""

        def drawn(now: datetime) -> str:
            payload = broadcast_payload(
                _broadcast(), channel="France 2", zone=GUIDE_ZONE, now=now, source=PUBLISHER
            )
            return _card(broadcast_item(payload, "get_tv_guide_tool"), "en")

        while_on_air = drawn(READ_AT)
        the_day_after = drawn(READ_AT + timedelta(days=1))

        assert while_on_air == the_day_after

    def test_the_live_view_says_what_follows_on_the_guide_s_clock(self) -> None:
        following = TvBroadcastBriefResponse(
            title="Journal de la nuit",
            start_at=datetime(2026, 11, 27, 21, 45, tzinfo=UTC),
            stop_at=datetime(2026, 11, 27, 22, 30, tzinfo=UTC),
            genre=TvGenre.NEWS,
        )
        payload = {
            **broadcast_payload(_broadcast(), channel="France 2", zone=GUIDE_ZONE, now=READ_AT),
            "then": following_payload(following, GUIDE_ZONE),
        }
        item = broadcast_item(payload, "get_tv_guide_tool")

        # French typography: a no-break space before the colon, never a line break there.
        assert "Ensuite à 22:45\u00a0: Journal de la nuit" in _card(item, "fr")
        assert "Then at 10:45 PM: Journal de la nuit" in _card(item, "en")

    def test_a_genre_the_guide_did_not_state_has_no_chip(self) -> None:
        markup = _broadcast_card("fr", genre=TvGenre.OTHER)

        assert ">Autre<" not in markup

    def test_a_matched_film_brings_its_rating_and_its_poster_stands_in(self) -> None:
        film = TvFilmMatchResponse(
            tmdb_id=603, vote_average=8.24, vote_count=26543, poster_url="/api/v1/media/images/p"
        )

        markup = _broadcast_card("fr", image_url=None, film=film)

        assert media_card_label("broadcast_film_rating", "fr", rating="8,2") in markup
        assert 'src="/api/v1/media/images/p"' in markup

    def test_a_whole_broadcast_reads_its_description_once_and_its_credits(self) -> None:
        description = "Malotru revient à Paris. " + "Une longue suite. " * 40 + "La fin."
        payload = {
            **broadcast_payload(
                _broadcast(synopsis=description[:60] + "…"),
                channel="France 2",
                zone=GUIDE_ZONE,
                now=READ_AT,
            ),
            "description": description,
            "credits": {
                "director": ["Éric Rochant"],
                "actor": ["Mathieu Kassovitz", "Léa Drucker"],
            },
        }

        markup = _card(broadcast_item(payload, "get_tv_broadcast_tool"), "fr")

        assert markup.count("La fin.") == 1
        assert description[:60] + "…" not in markup
        assert "<dt>Réalisation</dt><dd>Éric Rochant</dd>" in markup
        assert "<dt>Avec</dt><dd>Mathieu Kassovitz, Léa Drucker</dd>" in markup

    def test_chinese_parts_two_names_with_its_own_comma(self) -> None:
        payload = {
            **broadcast_payload(_broadcast(), channel="France 2", zone=GUIDE_ZONE, now=READ_AT),
            "credits": {"actor": ["A", "B"]},
        }

        markup = _card(broadcast_item(payload, "get_tv_broadcast_tool"), "zh-CN")

        assert "<dd>A、B</dd>" in markup

    def test_what_the_guide_does_not_say_is_never_drawn(self) -> None:
        bare = _broadcast(
            subtitle=None,
            synopsis=None,
            image_url=None,
            season=None,
            episode=None,
            year=None,
            is_new=False,
            has_subtitles=False,
            age_rating=None,
        )
        payload = broadcast_payload(bare, channel="France 2", zone=GUIDE_ZONE, now=READ_AT)

        markup = _card(broadcast_item(payload, "get_tv_guide_tool"), "fr")

        assert "<img" not in markup
        assert "lia-card__source" not in markup
        for absent in ("broadcast_new", "broadcast_rerun", "broadcast_subtitles"):
            assert media_card_label(absent, "fr") not in markup
        assert "Saison" not in markup and "Épisode" not in markup
        assert "TMDB" not in markup

    def test_hostile_words_are_escaped_and_a_hostile_address_is_dropped(self) -> None:
        markup = _broadcast_card(
            "en", title='<img src=x onerror="alert(1)">', image_url="javascript:alert(1)"
        )

        assert "<img src=x" not in markup
        assert "&lt;img src=x" in markup
        assert "javascript:" not in markup


def _film(**values: Any) -> CinemaFilmResponse:
    fields: dict[str, Any] = {
        "tmdb_id": 603,
        "title": "Matrix",
        "original_title": "The Matrix",
        "release_date": date(1999, 6, 23),
        "overview": "Un pirate découvre la vérité sur son monde.",
        "vote_average": 8.24,
        "vote_count": 26543,
        "poster_url": "/api/v1/media/images/poster",
    }
    fields.update(values)
    return CinemaFilmResponse(**fields)


def _film_card(language: str, film: CinemaFilmResponse | None = None) -> str:
    payload = film_payload(film or _film())
    return _card(film_item(payload, "list_cinema_films_tool"), language)


class TestAFilm:
    @pytest.mark.parametrize("language", LANGUAGES)
    def test_its_card_reads_tmdb_s_facts_in_the_reader_s_language(self, language: str) -> None:
        markup = _film_card(language)

        assert 'class="lia-card lia-film' in markup
        assert 'href="https://www.themoviedb.org/movie/603"' in markup
        assert media_card_label("film_original_title", language, title="The Matrix") in markup
        release = media_card_label(
            "film_release", language, date=long_day_text("1999-06-23", language)
        )
        assert release in markup
        rating = "8.2" if language in ("en", "zh-CN") else "8,2"
        assert media_card_label("film_rating", language, rating=rating) in markup
        votes = media_card_label(
            "film_votes_other", language, formatted=count_text(26543, language)
        )
        assert votes in markup
        assert 'src="/api/v1/media/images/poster"' in markup
        assert '<span translate="no">TMDB</span>' in markup

    @staticmethod
    def _detail_card(code: str | None, reader: str, overview: str | None = "A hacker.") -> str:
        """A film read whole, as the detail tool emits it: the only payload naming its synopsis's
        language."""
        detail = CinemaFilmDetailResponse(film=_film(overview=overview), overview_language=code)
        return _card(film_item(film_detail_payload(detail), "get_film_details_tool"), reader)

    def test_a_synopsis_in_another_of_the_six_says_which_before_its_words(self) -> None:
        markup = self._detail_card("en", "fr")

        note = '<p class="lia-film__overview-note">Synopsis disponible seulement en anglais</p>'
        synopsis = '<div class="lia-film__synopsis" lang="en">'
        assert note in markup and synopsis in markup
        # Said first, as the page says it; the words then carry their own language.
        assert markup.index(note) < markup.index(synopsis) < markup.index("A hacker.")

    def test_a_language_beyond_the_six_is_said_never_named_wrongly(self) -> None:
        markup = self._detail_card("ko", "fr")

        assert (
            '<p class="lia-film__overview-note">Synopsis disponible seulement dans une autre '
            "langue</p>"
        ) in markup
        assert '<div class="lia-film__synopsis" lang="ko">' in markup

    @pytest.mark.parametrize(("code", "reader"), [("fr", "fr"), ("zh", "zh-CN"), ("en-US", "en")])
    def test_no_note_for_the_reader_s_own_language(self, code: str, reader: str) -> None:
        markup = self._detail_card(code, reader)

        assert "lia-film__overview-note" not in markup
        # The words still say their language.
        assert f'<div class="lia-film__synopsis" lang="{code}">' in markup

    def test_no_note_and_no_language_where_nothing_is_known(self) -> None:
        unknown = self._detail_card(None, "fr")
        silent = self._detail_card("en", "fr", overview=None)

        assert "lia-film__overview-note" not in unknown + silent
        assert "lia-film__synopsis" not in unknown

    def test_its_year_is_read_once_in_its_release_line(self) -> None:
        markup = _film_card("en")

        assert markup.count("1999") == 1

    def test_a_film_nobody_rated_says_so(self) -> None:
        markup = _film_card("fr", _film(vote_average=None, vote_count=0))

        assert media_card_label("film_no_rating", "fr") in markup
        assert "/10" not in markup

    def test_a_rating_it_cannot_read_is_no_line_never_not_rated(self) -> None:
        markup = _film_card("fr", _film(vote_average=None, vote_count=12))

        assert media_card_label("film_no_rating", "fr") not in markup
        assert "/10" not in markup

    def test_its_original_title_is_said_only_when_it_differs(self) -> None:
        markup = _film_card("fr", _film(original_title="Matrix"))

        assert "Titre original" not in markup

    def test_its_detail_reads_its_people_its_runtime_and_its_trailer(self) -> None:
        detail = CinemaFilmDetailResponse(
            film=_film(),
            runtime_minutes=136,
            genres=["Action", "Science-Fiction"],
            tagline="Bienvenue dans le monde réel.",
            regional_release=date(1999, 6, 23),
            regional_release_kind="limited",
            certification="12",
            directors=[CinemaPersonResponse(name="Lana Wachowski")],
            cast=[CinemaPersonResponse(name="Keanu Reeves", role="Neo")],
            trailer=CinemaTrailerResponse(
                url="https://www.youtube.com/watch?v=vKQi3bBA1y8", kind="Trailer"
            ),
        )
        payload = film_detail_payload(detail)

        markup = _card(film_item(payload, "get_film_details_tool"), "fr")

        assert runtime_text(136, "fr") in markup
        for fact in ("Action", "Science-Fiction", "Bienvenue dans le monde réel.", "12"):
            assert fact in markup
        assert "<dt>Réalisation</dt><dd>Lana Wachowski</dd>" in markup
        assert "<dt>Distribution</dt><dd>Keanu Reeves (Neo)</dd>" in markup
        assert 'href="https://www.youtube.com/watch?v=vKQi3bBA1y8"' in markup
        assert media_card_label("film_trailer", "fr") in markup
        assert "Sortie limitée le 23 juin 1999" in markup
        assert media_card_label("film_certification", "fr", value="12") in markup

    def test_a_teaser_is_called_a_teaser(self) -> None:
        detail = CinemaFilmDetailResponse(
            film=_film(),
            trailer=CinemaTrailerResponse(url="https://www.youtube.com/watch?v=abc", kind="Teaser"),
        )

        markup = _card(film_item(film_detail_payload(detail), "get_film_details_tool"), "fr")

        assert media_card_label("film_teaser", "fr") in markup
        assert media_card_label("film_trailer", "fr") not in markup

    def test_a_chinese_reader_reads_a_role_in_full_width_brackets(self) -> None:
        detail = CinemaFilmDetailResponse(
            film=_film(), cast=[CinemaPersonResponse(name="基努·里维斯", role="尼奥")]
        )

        markup = _card(film_item(film_detail_payload(detail), "get_film_details_tool"), "zh-CN")

        assert "基努·里维斯（尼奥）" in markup

    def test_a_trailer_that_is_not_a_web_page_is_no_link(self) -> None:
        payload = {**film_payload(_film()), "trailer_url": "javascript:alert(1)"}

        markup = _card(film_item(payload, "get_film_details_tool"), "fr")

        assert "javascript:" not in markup
        assert media_card_label("film_trailer", "fr") not in markup


def _airing(start: datetime, *, name: str = "Arte") -> dict[str, object]:
    airing = TvAiringResponse(
        channel=TvChannelResponse(source_id="arte.fr", name=name),
        broadcast=TvBroadcastResponse(
            channel_id="arte.fr",
            start_at=start,
            stop_at=start + timedelta(hours=2),
            title="Matrix",
            genre=TvGenre.MOVIE,
        ),
    )
    return airing_payload(airing, zone=GUIDE_ZONE, country="FR")


#: 19:55 and 20:10 UTC: 20:55 and 21:10 on the French guide's clock.
SATURDAY = datetime(2026, 11, 28, 19, 55, tzinfo=UTC)
MONDAY = datetime(2026, 11, 30, 20, 10, tzinfo=UTC)


def _on_tv_card(language: str, *, airings: list[dict[str, object]], total: int | None) -> str:
    payload = {**film_payload(_film()), "airings": airings, "airings_total": total}
    return _card(film_item(payload, "get_film_details_tool"), language)


class TestWhereToSeeAFilmOnTv:
    @pytest.mark.parametrize("language", LANGUAGES)
    def test_its_first_broadcasts_read_on_their_guide_s_clock_then_how_many_more(
        self, language: str
    ) -> None:
        markup = _on_tv_card(language, airings=[_airing(SATURDAY), _airing(MONDAY)], total=4)

        assert media_card_label("film_on_tv", language) in markup
        assert markup.count("<li>") == 2
        assert calendar_day_text("2026-11-28", language) in markup
        assert f'<time datetime="{SATURDAY.isoformat()}">' in markup
        more = media_card_label("film_airings_more_other", language, count="2")
        assert more in markup

    def test_an_english_reader_reads_the_guide_s_hour_as_english_writes_it(self) -> None:
        markup = _on_tv_card("en", airings=[_airing(SATURDAY)], total=1)

        assert ">8:55 PM</time>" in markup
        assert "more broadcast" not in markup

    def test_a_french_reader_reads_it_in_full(self) -> None:
        markup = _on_tv_card("fr", airings=[_airing(SATURDAY)], total=2)

        assert "Arte, samedi 28 novembre 2026 à " in markup
        assert ">20:55</time>" in markup
        assert "et 1 autre diffusion" in markup

    def test_the_card_lists_its_first_broadcasts_and_counts_the_rest_exactly(self) -> None:
        markup = _on_tv_card("fr", airings=[_airing(SATURDAY)] * 7, total=7)

        assert markup.count("<li>") == 3
        assert "et 4 autres diffusions" in markup

    @pytest.mark.parametrize("total", [None, 0], ids=["not-read", "airs-nowhere"])
    def test_a_guide_nobody_read_or_one_airing_it_nowhere_draws_no_line(
        self, total: int | None
    ) -> None:
        markup = _on_tv_card("fr", airings=[], total=total)

        assert media_card_label("film_on_tv", "fr") not in markup

    def test_a_broadcast_it_cannot_place_is_not_drawn_and_is_counted(self) -> None:
        unnamed = {**_airing(MONDAY), "channel": ""}

        markup = _on_tv_card("fr", airings=[unnamed, _airing(SATURDAY)], total=2)

        assert markup.count("<li>") == 1
        assert "et 1 autre diffusion" in markup

    def test_a_hostile_channel_name_is_escaped(self) -> None:
        markup = _on_tv_card("fr", airings=[_airing(SATURDAY, name="<b>Arte</b>")], total=1)

        assert "<b>Arte</b>" not in markup
        assert "&lt;b&gt;Arte&lt;/b&gt;" in markup

    def test_a_kept_film_reads_its_next_broadcast_and_never_says_it_is_kept(self) -> None:
        kept = WatchlistItemResponse(
            tmdb_id=603,
            title="Matrix",
            release_date=date(1999, 6, 23),
            added_at=READ_AT,
            next_airing=TvAiringResponse(
                channel=TvChannelResponse(source_id="arte.fr", name="Arte"),
                broadcast=TvBroadcastResponse(
                    channel_id="arte.fr",
                    start_at=SATURDAY,
                    stop_at=SATURDAY + timedelta(hours=2),
                    title="Matrix",
                    genre=TvGenre.MOVIE,
                ),
            ),
            airings_total=3,
        )
        payload = watchlist_film_payload(kept, zone=GUIDE_ZONE, country="FR")

        markup = _card(film_item(payload, "get_watchlist_tool"), "fr")

        assert markup.count("<li>") == 1 and ">20:55</time>" in markup
        assert "et 2 autres diffusions" in markup
        # A later change of the person's list would make a stored « kept » false: the card
        # is the same whether the payload says the film is kept or not.
        unsaid = {key: value for key, value in payload.items() if key != "kept"}
        assert _card(film_item(unsaid, "get_watchlist_tool"), "fr") == markup
