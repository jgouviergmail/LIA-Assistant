"""Where a film comes from: the origin vocabulary, TMDB's record read, and the cut itself."""

from __future__ import annotations

from typing import Any

import pytest

from src.core.constants import MEDIA_CINEMA_ORIGIN_COUNTRIES_MAX
from src.domains.media import cinema_origins
from src.domains.media.cinema_origins import (
    ORIGIN_AREAS,
    ORIGIN_COUNTRIES,
    CinemaOrigin,
    assert_origins_complete,
    comes_from,
    origin_countries_from,
)
from src.infrastructure.startup.errors import StartupCompletenessError

pytestmark = pytest.mark.unit


class TestTheVocabulary:
    def test_every_origin_is_a_country_or_a_part_of_the_world_never_both(self) -> None:
        assert_origins_complete()
        assert set(ORIGIN_COUNTRIES) | set(ORIGIN_AREAS) == set(CinemaOrigin)
        assert not set(ORIGIN_COUNTRIES) & set(ORIGIN_AREAS)

    def test_a_country_sits_in_one_part_of_the_world(self) -> None:
        seen: dict[str, CinemaOrigin] = {}
        for area, codes in ORIGIN_AREAS.items():
            for code in codes:
                assert code not in seen, f"{code} in {seen.get(code)} and {area}"
                seen[code] = area

    @pytest.mark.parametrize(
        ("origin", "area"),
        [
            (CinemaOrigin.US, CinemaOrigin.NORTH_AMERICA),
            (CinemaOrigin.CA, CinemaOrigin.NORTH_AMERICA),
            (CinemaOrigin.QUEBEC, CinemaOrigin.NORTH_AMERICA),
            (CinemaOrigin.FR, CinemaOrigin.EUROPE),
            (CinemaOrigin.GB, CinemaOrigin.EUROPE),
            (CinemaOrigin.RU, CinemaOrigin.EUROPE),
            (CinemaOrigin.IT, CinemaOrigin.EUROPE),
            (CinemaOrigin.ES, CinemaOrigin.EUROPE),
            (CinemaOrigin.DE, CinemaOrigin.EUROPE),
            (CinemaOrigin.CN, CinemaOrigin.ASIA),
            (CinemaOrigin.KR, CinemaOrigin.ASIA),
            (CinemaOrigin.JP, CinemaOrigin.ASIA),
            (CinemaOrigin.IN, CinemaOrigin.ASIA),
        ],
    )
    def test_a_country_one_can_ask_for_is_in_the_part_one_expects(
        self, origin: CinemaOrigin, area: CinemaOrigin
    ) -> None:
        """A film kept by a country is kept by its part of the world too."""
        assert ORIGIN_COUNTRIES[origin] in ORIGIN_AREAS[area]

    def test_mexico_is_latin_america_as_a_cinema_reads_it(self) -> None:
        assert "MX" in ORIGIN_AREAS[CinemaOrigin.LATIN_AMERICA]
        assert "MX" not in ORIGIN_AREAS[CinemaOrigin.NORTH_AMERICA]

    def test_a_country_in_two_parts_refuses_the_boot(self, monkeypatch: pytest.MonkeyPatch) -> None:
        twice = {
            **ORIGIN_AREAS,
            CinemaOrigin.ASIA: ORIGIN_AREAS[CinemaOrigin.ASIA] | {"FR"},
        }
        monkeypatch.setattr(cinema_origins, "ORIGIN_AREAS", twice)
        with pytest.raises(StartupCompletenessError, match="two parts"):
            assert_origins_complete()

    def test_an_origin_of_no_kind_refuses_the_boot(self, monkeypatch: pytest.MonkeyPatch) -> None:
        missing = {
            origin: code
            for origin, code in ORIGIN_COUNTRIES.items()
            if origin is not CinemaOrigin.JP
        }
        monkeypatch.setattr(cinema_origins, "ORIGIN_COUNTRIES", missing)
        with pytest.raises(StartupCompletenessError, match="one kind"):
            assert_origins_complete()

    def test_a_country_choice_outside_every_part_refuses_the_boot(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        without = {
            **ORIGIN_AREAS,
            CinemaOrigin.ASIA: ORIGIN_AREAS[CinemaOrigin.ASIA] - {"JP"},
        }
        monkeypatch.setattr(cinema_origins, "ORIGIN_AREAS", without)
        with pytest.raises(StartupCompletenessError, match="no part"):
            assert_origins_complete()


class TestTheRecord:
    def test_the_origin_is_what_the_record_names(self) -> None:
        payload = {
            "origin_country": ["US"],
            "production_countries": [{"iso_3166_1": "US"}, {"iso_3166_1": "DE"}],
        }
        # Whoever financed it is a wider set: read only where the origin is empty.
        assert origin_countries_from(payload) == ("US",)

    def test_an_empty_origin_falls_back_on_who_produced_it(self) -> None:
        payload = {
            "origin_country": [],
            "production_countries": [{"iso_3166_1": "FR", "name": "France"}, {"iso_3166_1": "BE"}],
        }
        assert origin_countries_from(payload) == ("FR", "BE")

    @pytest.mark.parametrize(
        "payload",
        [
            {},
            {"origin_country": None, "production_countries": None},
            {"origin_country": "US"},
            {"origin_country": [None, 7, "", "USA", "u", {"iso_3166_1": "US"}]},
            {"production_countries": ["FR", {"name": "France"}, {"iso_3166_1": 33}]},
        ],
    )
    def test_a_record_that_names_no_country_gives_none(self, payload: dict[str, Any]) -> None:
        assert origin_countries_from(payload) == ()

    def test_codes_are_read_once_each_in_order_whatever_their_case(self) -> None:
        assert origin_countries_from({"origin_country": ["fr", " BE ", "FR", "ca"]}) == (
            "FR",
            "BE",
            "CA",
        )

    def test_a_record_naming_many_countries_is_held_to_the_published_bound(self) -> None:
        many = [f"{chr(65 + index)}{chr(90 - index)}" for index in range(12)]
        assert len(origin_countries_from({"origin_country": many})) == (
            MEDIA_CINEMA_ORIGIN_COUNTRIES_MAX
        )


class TestTheCut:
    def test_a_film_comes_from_each_of_its_countries(self) -> None:
        coproduction = ("FR", "BE")
        assert comes_from(CinemaOrigin.FR, coproduction, "fr")
        assert comes_from(CinemaOrigin.EUROPE, coproduction, "fr")
        assert not comes_from(CinemaOrigin.US, coproduction, "fr")
        assert not comes_from(CinemaOrigin.ASIA, coproduction, "fr")

    def test_quebec_is_a_canadian_film_whose_original_language_is_french(self) -> None:
        assert comes_from(CinemaOrigin.QUEBEC, ("CA",), "fr")
        assert not comes_from(CinemaOrigin.QUEBEC, ("CA",), "en")
        assert not comes_from(CinemaOrigin.QUEBEC, ("CA",), None)
        # A French film made in France is no Québec film.
        assert not comes_from(CinemaOrigin.QUEBEC, ("FR",), "fr")

    def test_canada_holds_every_canadian_film_quebec_s_included(self) -> None:
        assert comes_from(CinemaOrigin.CA, ("CA",), "fr")
        assert comes_from(CinemaOrigin.CA, ("CA",), "en")
        assert comes_from(CinemaOrigin.NORTH_AMERICA, ("CA",), "fr")

    def test_the_united_kingdom_is_not_the_united_states(self) -> None:
        """Two countries sharing a language are told apart: the reason the record is read."""
        assert comes_from(CinemaOrigin.GB, ("GB",), "en")
        assert not comes_from(CinemaOrigin.US, ("GB",), "en")
        assert comes_from(CinemaOrigin.US, ("US", "GB"), "en")

    def test_a_film_with_no_country_comes_from_nowhere(self) -> None:
        for origin in CinemaOrigin:
            assert not comes_from(origin, (), "en")

    def test_a_country_of_no_part_is_kept_by_no_part(self) -> None:
        """Antarctica is declared in no part: its film is kept by none, and by no country."""
        for origin in CinemaOrigin:
            assert not comes_from(origin, ("AQ",), "en")
