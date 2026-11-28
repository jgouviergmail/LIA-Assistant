"""The Media cards' facts are written as the Media page writes them (lot F, 2026-11-27).

The page formats through ``Intl`` (``lib/media/format.ts``, ``lib/format.ts``) and its
``media.*`` keys; the cards are drawn on the server, so each rule is pinned here on
the values the page gives: a rating half up to a tenth (``Math.round``), whole when
whole; a count grouped from a thousand (``useGrouping`` on, Spanish included); a
runtime in the page's words; a release on its long date; a TV day no zone can move.
"""

from __future__ import annotations

import pytest

from src.domains.agents.display.components import media_facts
from src.domains.agents.display.components.media_facts import (
    calendar_day_text,
    count_text,
    credit_lines,
    episode_text,
    genre_text,
    long_day_text,
    rating_text,
    role_text,
    runtime_text,
    votes_text,
)
from src.domains.media.tv_genres import TvGenre
from src.domains.media.xmltv_parser import CREDIT_ROLES

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("language", "count", "expected"),
    [
        ("fr", 26543, "26 543"),
        ("en", 26543, "26,543"),
        ("de", 26543, "26.543"),
        ("it", 1234567, "1.234.567"),
        ("zh-CN", 26543, "26,543"),
        ("es", 6211, "6.211"),
        ("es", 12345, "12.345"),
        ("fr", 999, "999"),
        ("en", 0, "0"),
    ],
)
def test_a_count_is_grouped_as_the_page_groups_it(language: str, count: int, expected: str) -> None:
    assert count_text(count, language) == expected


@pytest.mark.parametrize(
    ("value", "language", "expected"),
    [
        (7.44, "fr", "7,4"),
        (7.44, "en", "7.4"),
        (7.0, "de", "7"),
        (7.96, "fr", "8"),
        (0, "fr", "0"),
        (10, "zh-CN", "10"),
        # Ties go up, as the page's `Math.round` takes them (Python's `round` would not).
        (7.45, "fr", "7,5"),
        (7.25, "en", "7.3"),
        (8.05, "fr", "8,1"),
    ],
)
def test_a_rating_is_rounded_half_up_to_a_tenth_and_whole_when_whole(
    value: float, language: str, expected: str
) -> None:
    assert rating_text(value, language) == expected


@pytest.mark.parametrize("value", [None, True, "8.2", -1, 10.5, float("nan")])
def test_a_rating_it_cannot_read_is_no_rating(value: object) -> None:
    assert rating_text(value, "fr") == ""


def test_one_vote_is_singular_and_none_is_no_line() -> None:
    assert votes_text(1, "fr") == "1 vote"
    assert votes_text(2, "fr") == "2 votes"
    assert votes_text(None, "fr") == ""
    assert votes_text(-3, "fr") == ""


def test_an_episode_needs_its_number_and_names_its_season_when_known() -> None:
    assert episode_text(2, 5, "fr") == "Saison 2, épisode 5"
    assert episode_text(None, 5, "en") == "Episode 5"
    assert episode_text(2, None, "fr") == ""
    assert episode_text(2, 5, "zh-CN") == "第 2 季第 5 集"


@pytest.mark.parametrize(
    ("minutes", "language", "expected"),
    [
        (136, "fr", "2 h 16"),
        (136, "en", "2 h 16 min"),
        (136, "de", "2 Std. 16"),
        (65, "fr", "1 h 05"),
        (120, "it", "2 h"),
        (45, "en", "45 min"),
        (95, "zh-CN", "1 小时 35 分"),
    ],
)
def test_a_runtime_reads_in_the_page_s_words(minutes: int, language: str, expected: str) -> None:
    assert runtime_text(minutes, language) == expected


@pytest.mark.parametrize("minutes", [0, None, -5, "95"])
def test_a_runtime_it_cannot_read_is_no_runtime(minutes: object) -> None:
    assert runtime_text(minutes, "fr") == ""


def test_every_stated_genre_has_its_name_and_other_has_no_chip() -> None:
    assert set(media_facts._GENRE_LABELS) == set(TvGenre) - {TvGenre.OTHER}
    assert genre_text("documentary", "fr") == "Documentaire"
    # A broadcast the guide gave no label falls in `other`: an absence, never a fact.
    assert genre_text("other", "fr") == ""
    assert genre_text("telenovela", "fr") == ""


def test_every_credit_role_of_the_parser_has_its_label() -> None:
    assert set(media_facts._CREDIT_LABELS) == set(CREDIT_ROLES)


def test_credits_follow_the_section_s_order_and_skip_empty_names() -> None:
    lines = credit_lines(
        {"writer": ["Alix"], "director": ["Éric", ""], "actor": [], "camera": ["X"]}, "fr"
    )

    assert lines == [("Réalisation", "Éric"), ("Scénario", "Alix")]


def test_a_character_stands_in_the_brackets_of_the_reader_s_language() -> None:
    assert role_text("Keanu Reeves", "Neo", "fr") == "Keanu Reeves (Neo)"
    assert role_text("基努·里维斯", "尼奥", "zh-CN") == "基努·里维斯（尼奥）"
    assert role_text("Keanu Reeves", "", "fr") == "Keanu Reeves"


@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("fr", "vendredi 27 novembre 2026"),
        ("en", "Friday, November 27, 2026"),
        ("de", "Freitag, 27. November 2026"),
    ],
)
def test_a_tv_day_is_named_in_full_and_stays_that_day(language: str, expected: str) -> None:
    assert calendar_day_text("2026-11-27", language).lower() == expected.lower()


@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("fr", "23 juin 1999"),
        ("en", "June 23, 1999"),
        ("de", "23. Juni 1999"),
        ("es", "23 de junio de 1999"),
        ("it", "23 giugno 1999"),
        ("zh-CN", "1999年6月23日"),
    ],
)
def test_a_release_reads_on_the_page_s_long_date(language: str, expected: str) -> None:
    assert long_day_text("1999-06-23", language) == expected


def test_a_day_it_cannot_read_is_no_day() -> None:
    assert calendar_day_text("vendredi", "fr") == ""
    assert calendar_day_text(None, "fr") == ""
    assert long_day_text("1999-13-45", "fr") == ""
