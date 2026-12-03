"""A Media card speaks the Media page's words, in all six languages (lot F, 2026-11-27).

The cards are drawn on the server (``core/i18n_media_cards.py``), the page in the
browser (``media.*`` in ``apps/web/locales``): two stores of one vocabulary. This
holds every card label equal to the page's key it was taken from, placeholders
included (``{{x}}`` on the page, ``{x}`` on the server), so a reworded page cannot
leave the chat with the former words.
"""

from __future__ import annotations

import json
import re
from functools import cache
from pathlib import Path
from typing import Any, get_args

import pytest

from src.core.i18n_media_cards import (
    _LABELS,
    MediaCardLabel,
    media_card_label,
    overview_language_note,
)
from src.domains.media.tv_genres import TvGenre

pytestmark = pytest.mark.unit

_LOCALES = Path(__file__).resolve().parents[5] / "apps" / "web" / "locales"
#: The web locale's folder of each backend language (Chinese is ``zh`` there).
_FOLDERS: dict[str, str] = {
    "en": "en",
    "fr": "fr",
    "de": "de",
    "es": "es",
    "it": "it",
    "zh-CN": "zh",
}

#: Every card label, and the page's key it is the server's copy of.
_PAGE_KEYS: dict[str, str] = {
    "series_creators": "media.stream.creators",
    "series_seasons_one": "media.stream.seasons_one",
    "series_seasons_other": "media.stream.seasons_other",
    "series_episodes_one": "media.stream.episodes_one",
    "series_episodes_other": "media.stream.episodes_other",
    "series_episode_runtime": "media.stream.episode_duration",
    "stream_unknown": "media.stream.offers.unknown",
    "stream_subscription": "media.stream.modes.flatrate",
    "stream_free": "media.stream.modes.free_ads",
    "stream_rental": "media.stream.modes.rent",
    "stream_purchase": "media.stream.modes.buy",
    "broadcast_new": "media.tv.broadcast.new",
    "broadcast_rerun": "media.tv.broadcast.rerun",
    "broadcast_subtitles": "media.tv.broadcast.subtitles",
    "broadcast_audio_described": "media.tv.broadcast.audio_described",
    "broadcast_age": "media.tv.broadcast.age",
    "season_episode": "media.tv.broadcast.season_episode",
    "episode": "media.tv.broadcast.episode",
    "broadcast_film_rating": "media.tv.broadcast.film_rating",
    "credit_director": "media.tv.credits.director",
    "credit_actor": "media.tv.credits.actor",
    "credit_presenter": "media.tv.credits.presenter",
    "credit_guest": "media.tv.credits.guest",
    "credit_writer": "media.tv.credits.writer",
    "credit_producer": "media.tv.credits.producer",
    "film_release": "media.cinema.film.release",
    "film_release_limited": "media.cinema.film.release_limited",
    "film_directors": "media.cinema.film.directors",
    "film_producers": "media.cinema.film.producers",
    "film_cast": "media.cinema.film.cast",
    "film_trailer": "media.cinema.film.trailer",
    "film_original_title": "media.cinema.film.original_title",
    "film_rating": "media.cinema.film.rating",
    "film_votes_one": "media.cinema.film.votes_one",
    "film_votes_other": "media.cinema.film.votes_other",
    "film_no_rating": "media.cinema.film.no_rating",
    "film_certification": "media.cinema.film.certification",
    "broadcast_following": "media.tv.broadcast.following",
    "film_overview_language": "media.cinema.film.overview_language",
    "film_overview_other_language": "media.cinema.film.overview_other_language",
    "broadcast_source": "media.tv.source",
    "film_teaser": "media.cinema.film.teaser",
    "duration_hours_minutes": "media.duration.hours_minutes",
    "duration_hours": "media.duration.hours",
    "duration_minutes": "media.duration.minutes",
    "film_on_tv": "media.cinema.film.on_tv",
    "film_airing": "media.cinema.film.airing",
    "film_airings_more_one": "media.cinema.film.airings_more_one",
    "film_airings_more_other": "media.cinema.film.airings_more_other",
    # `other` has no card label: the cards draw no chip for a genre nobody stated.
    **{
        f"genre_{genre.value}": f"media.tv.genres.{genre.value}"
        for genre in TvGenre
        if genre is not TvGenre.OTHER
    },
}


@cache
def _locale(folder: str) -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(
        (_LOCALES / folder / "translation.json").read_text(encoding="utf-8")
    )
    return loaded


def _page_text(language: str, label: str) -> str:
    node: Any = _locale(_FOLDERS[language])
    for part in _PAGE_KEYS[label].split("."):
        node = node[part]
    assert isinstance(node, str), _PAGE_KEYS[label]
    return node.replace("{{", "{").replace("}}", "}")


# Archived cards add context absent from the live sheet. These are not page copies:
# first airing labels the historical date; the observation warns against treating a
# saved offer as current; the internal CTA opens the live Media page from the chat.
_ARCHIVE_LABELS = {"series_release", "stream_observed", "stream_open"}


def test_every_card_label_names_the_page_key_it_copies() -> None:
    assert set(_PAGE_KEYS) | _ARCHIVE_LABELS == set(get_args(MediaCardLabel)) == set(_LABELS)
    assert not set(_PAGE_KEYS) & _ARCHIVE_LABELS


def test_every_card_label_is_held_in_the_six_languages() -> None:
    assert all(set(texts) == set(_FOLDERS) for texts in _LABELS.values())


def test_every_card_label_is_the_page_s_words() -> None:
    drift = [
        (label, language, text, _page_text(language, label))
        for label, texts in _LABELS.items()
        if label in _PAGE_KEYS
        for language, text in texts.items()
        if text != _page_text(language, label)
    ]

    assert not drift, f"the cards and the page say different words: {drift}"


@pytest.mark.parametrize("label", ["stream_observed", "stream_open"])
def test_an_archived_card_names_the_section_as_the_navigation_does(label: str) -> None:
    """« Open in Media » sends the reader to a section the header names: in its words."""
    unnamed = [
        (language, _LABELS[label][language])
        for language, folder in _FOLDERS.items()
        if _locale(folder)["navigation"]["media"] not in _LABELS[label][language]
    ]

    assert not unnamed, f"the card names a section the header does not show: {unnamed}"


class TestTheSynopsisNote:
    """What a film card says of a synopsis in another language than its reader's."""

    @pytest.mark.parametrize(
        ("code", "reader", "said"),
        [
            ("fr", "en", "Synopsis only available in French"),
            ("en", "fr", "Synopsis disponible seulement en anglais"),
            # TMDB's lower case is not the only spelling: a code is read by its language.
            ("EN", "fr", "Synopsis disponible seulement en anglais"),
            ("en-GB", "fr", "Synopsis disponible seulement en anglais"),
            ("zh", "de", "Inhaltsangabe nur auf Chinesisch verfügbar"),
            ("de", "zh-CN", "剧情简介仅有德语版本"),
        ],
    )
    def test_one_of_the_six_is_named_in_the_reader_s_language(
        self, code: str, reader: str, said: str
    ) -> None:
        assert overview_language_note(code, reader) == said

    @pytest.mark.parametrize(
        ("code", "reader"),
        [("fr", "fr"), ("fr-CA", "fr-FR"), ("zh", "zh"), ("zh-TW", "zh-CN"), ("en", "en-US")],
    )
    def test_the_reader_s_own_language_says_nothing(self, code: str, reader: str) -> None:
        assert overview_language_note(code, reader) is None

    @pytest.mark.parametrize("code", ["ko", "yue", "pt-BR", "cn"])
    def test_a_language_beyond_the_six_is_said_never_named_wrongly(self, code: str) -> None:
        assert overview_language_note(code, "en") == "Synopsis only available in another language"

    @pytest.mark.parametrize("code", [None, "", "   "])
    def test_an_unknown_language_says_nothing(self, code: str | None) -> None:
        assert overview_language_note(code, "en") is None

    def test_the_label_door_fills_a_language_of_the_label_s_own(self) -> None:
        # The reader's language is positional: a label may name {language} among its values.
        assert (
            media_card_label("film_overview_language", "en", language="Korean")
            == "Synopsis only available in Korean"
        )


#: A plain space before « : ? ! ; » in French: the mark may wrap alone onto the next line.
_FRENCH_PLAIN_SPACE = re.compile(r"(?<=\S) [:?!;]")


def _french_page_values(node: Any, path: str = "") -> list[tuple[str, str]]:
    if isinstance(node, dict):
        return [
            pair
            for key, value in node.items()
            for pair in _french_page_values(value, f"{path}.{key}" if path else key)
        ]
    return [(path, node)] if isinstance(node, str) else []


def test_every_french_media_word_keeps_its_no_break_space() -> None:
    """French typography (lot K): « : ? ! ; » follow a no-break space, on the cards and the page."""
    page = _locale("fr")
    page_values = _french_page_values(page["media"], "media") + _french_page_values(
        page["dashboard"]["briefing"]["cards"]["media"], "dashboard.briefing.cards.media"
    )
    cards = [(f"_LABELS.{label}", texts["fr"]) for label, texts in _LABELS.items()]

    loose = [
        (where, value) for where, value in page_values + cards if _FRENCH_PLAIN_SPACE.search(value)
    ]

    assert not loose, f"a French mark that can wrap alone: {loose}"
