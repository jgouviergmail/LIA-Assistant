"""Which TMDB film a TV film is: exact titles, a year that agrees, a slot that fits."""

from __future__ import annotations

from datetime import date

import pytest

from src.core.constants import MEDIA_TV_MATCH_TIE_CANDIDATES_MAX
from src.domains.media.cinema import Film
from src.domains.media.title_matching import (
    FILM_GENRES,
    candidates,
    decide,
    fits_slot,
    needs_runtimes,
    title_identity,
    title_match_key,
)
from src.domains.media.tv_genres import TvGenre, genre_for

pytestmark = pytest.mark.unit


def _film(tmdb_id: int, title: str, year: int | None, original: str | None = None) -> Film:
    return Film(
        tmdb_id=tmdb_id,
        title=title,
        original_title=original,
        release_date=date(year, 6, 1) if year else None,
    )


DUNE_1984 = _film(841, "Dune", 1984)
DUNE_2021 = _film(438631, "Dune", 2021)
DUNE_TWO = _film(693134, "Dune : Deuxième partie", 2024, "Dune: Part Two")


class TestTitleIdentity:
    @pytest.mark.parametrize(
        ("one", "other"),
        [
            ("Mission : Impossible", "Mission: Impossible"),
            ("L’Été meurtrier", "L'été meurtrier"),
            ("LE PARRAIN", "le  parrain"),
            ("Amélie", "Amelie"),
            ("Spider-Man", "Spider Man"),
            ("卧虎藏龙", "卧虎藏龙"),
            # Compatibility forms: full-width Latin and digits, a ligature, sharp s.
            ("Ｄｕｎｅ", "Dune"),
            ("２０１２", "2012"),
            ("Le ﬁlm", "Le film"),
            ("Die Straße", "Die Strasse"),
        ],
    )
    def test_spellings_of_one_title(self, one: str, other: str) -> None:
        assert title_identity(one) == title_identity(other)

    @pytest.mark.parametrize(
        ("one", "other"),
        [("Dune", "Dune : Deuxième partie"), ("Alien", "Aliens"), ("Heat", "The Heat")],
    )
    def test_different_titles(self, one: str, other: str) -> None:
        assert title_identity(one) != title_identity(other)

    def test_a_title_of_punctuation_only_has_no_key(self) -> None:
        assert title_identity(" !?… ") == ""
        assert title_match_key(" !?… ", 2020) is None

    def test_the_key_carries_the_year_or_says_there_is_none(self) -> None:
        assert title_match_key("Mission : Impossible", 1996) == "1996|mission impossible"
        assert title_match_key("Mission: Impossible", None) == "-|mission impossible"


class TestCandidates:
    RESULTS = [DUNE_TWO, DUNE_2021, DUNE_1984, DUNE_2021]

    def test_only_the_same_title_and_each_once(self) -> None:
        assert candidates(self.RESULTS, title_identity("Dune"), None) == [DUNE_2021, DUNE_1984]

    def test_the_original_title_counts(self) -> None:
        found = candidates(self.RESULTS, title_identity("Dune: Part Two"), None)
        assert found == [DUNE_TWO]

    @pytest.mark.parametrize(
        ("year", "expected"),
        [(2021, [DUNE_2021]), (2020, [DUNE_2021]), (1985, [DUNE_1984]), (2010, [])],
    )
    def test_a_stated_year_agrees_within_one(self, year: int, expected: list[Film]) -> None:
        assert candidates(self.RESULTS, title_identity("Dune"), year) == expected

    def test_a_film_with_no_date_cannot_vouch_for_a_year(self) -> None:
        assert candidates([_film(7, "Dune", None)], title_identity("Dune"), 2021) == []


class TestDecision:
    def test_one_film_agreeing_on_the_year_is_the_film(self) -> None:
        found = [DUNE_2021]
        assert not needs_runtimes(found, 2021, complete=True)
        assert decide(found, year=2021, slot_minutes=60, runtimes={}, complete=True) == DUNE_2021

    def test_without_a_year_the_slot_must_fit_even_for_one_film(self) -> None:
        found = [DUNE_2021]
        assert needs_runtimes(found, None, complete=True)
        assert (
            decide(found, year=None, slot_minutes=170, runtimes={438631: 155}, complete=True)
            == DUNE_2021
        )
        assert (
            decide(found, year=None, slot_minutes=95, runtimes={438631: 155}, complete=True) is None
        )
        assert decide(found, year=None, slot_minutes=170, runtimes={}, complete=True) is None

    def test_the_slot_tells_two_films_apart(self) -> None:
        musical = _film(82695, "Les Misérables", 2012)
        ladj = _film(586863, "Les Misérables", 2019)
        runtimes = {82695: 158, 586863: 104}
        found = [musical, ladj]
        assert (
            decide(found, year=None, slot_minutes=175, runtimes=runtimes, complete=True) == musical
        )
        assert decide(found, year=None, slot_minutes=115, runtimes=runtimes, complete=True) == ladj

    def test_two_films_fitting_the_slot_is_no_decision(self) -> None:
        found = [DUNE_2021, DUNE_1984]
        assert (
            decide(
                found, year=None, slot_minutes=150, runtimes={438631: 155, 841: 137}, complete=True
            )
            is None
        )

    def test_too_many_homonyms_is_no_match_and_asks_nothing(self) -> None:
        found = [_film(i, "Seul", 2000 + i) for i in range(MEDIA_TV_MATCH_TIE_CANDIDATES_MAX + 1)]
        assert not needs_runtimes(found, None, complete=True)
        assert decide(found, year=None, slot_minutes=90, runtimes={}, complete=True) is None

    def test_a_cut_search_decides_only_with_a_year(self) -> None:
        # More pages than were read: a homonym may sit on one nobody read.
        assert not needs_runtimes([DUNE_2021], None, complete=False)
        assert (
            decide([DUNE_2021], year=None, slot_minutes=170, runtimes={438631: 155}, complete=False)
            is None
        )
        # A stated year narrows the title enough for the pages that were read.
        assert decide([DUNE_2021], year=2021, slot_minutes=60, runtimes={}, complete=False) == (
            DUNE_2021
        )

    def test_nothing_found_is_nothing(self) -> None:
        assert not needs_runtimes([], None, complete=True)
        assert decide([], year=2020, slot_minutes=90, runtimes={}, complete=True) is None

    @pytest.mark.parametrize(
        ("runtime", "slot", "fits"),
        [
            (180, 190, True),
            (90, 190, False),
            (100, 90, True),
            (60, 90, False),
            (None, 90, False),
            (90, 0, False),
        ],
    )
    def test_a_slot_fits_a_runtime_within_its_tolerance(
        self, runtime: int | None, slot: float, fits: bool
    ) -> None:
        assert fits_slot(runtime, slot) is fits


def test_the_guides_film_labels_are_the_matched_genres() -> None:
    assert genre_for(["Film"], episodic=False) in FILM_GENRES
    assert genre_for(["Téléfilm"], episodic=False) is TvGenre.TV_MOVIE
    assert genre_for(["Série"], episodic=True) not in FILM_GENRES
