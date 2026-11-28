"""A card says each fact once (owner request 2026-11-24).

Measured on the reference corpus that day: an event's date chip repeated its
tear-off leaf, a route's arrival line repeated its title, an address card's
postal-code chip repeated its address line. Each fact now stands in one place,
and a fact the other place does not hold is never lost on the way.
"""

from __future__ import annotations

import pytest
from bs4 import BeautifulSoup

from src.domains.agents.display.components.base import RenderContext
from src.domains.agents.display.components.event_card import EventCard
from src.domains.agents.display.components.location_card import LocationCard
from src.domains.agents.display.components.route_card import RouteCard

pytestmark = pytest.mark.unit


def _soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "html.parser")


class TestAnEventSaysItsDateOnce:
    def _event(self, start: dict[str, str], language: str = "fr") -> BeautifulSoup:
        data = {
            "id": "e1",
            "summary": "Visite du jardin",
            "start": start,
            "end": {"dateTime": "2026-11-26T15:30:00+01:00"},
        }
        return _soup(
            EventCard().render(
                data, RenderContext(language=language, timezone="Europe/Paris"), with_wrapper=False
            )
        )

    @pytest.mark.parametrize(
        ("language", "words"),
        [
            ("fr", ["jeudi", "26", "novembre", "2026"]),
            ("en", ["Thursday", "26", "November", "2026"]),
        ],
    )
    def test_the_leaf_reads_the_whole_date_in_order(self, language: str, words: list[str]) -> None:
        card = self._event({"dateTime": "2026-11-26T14:00:00+01:00"}, language)
        leaf = card.select_one(".lia-event__date-sheet")
        assert leaf is not None
        # Read by a screen reader as well as by the eye: no longer decorative.
        assert leaf.get("aria-hidden") is None
        assert [part.get_text(strip=True) for part in leaf.find_all(recursive=False)] == words

    def test_no_chip_repeats_the_leaf_s_date(self) -> None:
        card = self._event({"dateTime": "2026-11-26T14:00:00+01:00"})
        chips = [chip.get_text(" ", strip=True) for chip in card.select(".lia-chip")]
        assert not any("jeudi" in chip for chip in chips)
        # The hours and the duration stay: the leaf does not say them.
        assert any("14:00" in chip for chip in chips)

    def test_a_date_no_leaf_can_draw_keeps_its_chip(self) -> None:
        card = self._event({"dateTime": "not a date"})
        assert card.select_one(".lia-event__date-sheet") is None
        assert card.select_one(".lia-chip.lia-chip--indigo") is not None


class TestARouteSaysItsDestinationOnce:
    def _route(self, **extra: object) -> BeautifulSoup:
        data = {
            "origin": "Gare de Lyon Part-Dieu",
            "destination": "Le Jardin des Saveurs",
            "travel_mode": "WALK",
            "duration_minutes": 35,
            "distance_meters": 2800,
            **extra,
        }
        return _soup(
            RouteCard().render(
                data, RenderContext(language="fr", timezone="Europe/Paris"), with_wrapper=False
            )
        )

    def test_a_route_with_no_clock_names_its_destination_in_its_title_alone(self) -> None:
        card = self._route()
        assert card.get_text(" ", strip=True).count("Le Jardin des Saveurs") == 1
        ends = card.select(".lia-route__endpoint")
        assert len(ends) == 1
        assert "Gare de Lyon Part-Dieu" in ends[0].get_text(" ", strip=True)
        # No clock chip stands apart from the ends any longer.
        assert not card.select(".lia-chip .material-symbols-outlined")

    def test_an_arrival_clock_keeps_its_line_without_repeating_the_place(self) -> None:
        card = self._route(departure_formatted="Demain 09:30", eta_formatted="Demain 10:05")
        departure, arrival = card.select(".lia-route__endpoint")
        assert departure.select_one(".lia-route__endpoint-clock").get_text() == "Demain 09:30"
        assert arrival.select_one(".lia-route__endpoint-clock").get_text() == "Demain 10:05"
        assert arrival.select_one(".lia-route__endpoint-value") is None
        assert card.get_text(" ", strip=True).count("Le Jardin des Saveurs") == 1


class TestAnAddressSaysItsCodeOnce:
    def _chips(
        self, address: str, country: str = "France", postal_code: str = "69002"
    ) -> list[str]:
        data = {
            "formatted_address": address,
            "locality": "Lyon",
            "country": country,
            "postal_code": postal_code,
        }
        card = _soup(LocationCard().render(data, RenderContext(language="fr"), with_wrapper=False))
        return [chip.get_text(" ", strip=True) for chip in card.select(".lia-chip")]

    def test_a_code_and_a_country_the_address_holds_are_not_chips(self) -> None:
        chips = self._chips("Place Bellecour, 69002 Lyon, France")
        assert not any("69002" in chip or "France" in chip for chip in chips)

    def test_a_code_the_address_lacks_keeps_its_chip(self) -> None:
        chips = self._chips("Place Bellecour, Lyon")
        assert any("69002" in chip for chip in chips)
        assert any("France" in chip for chip in chips)

    def test_a_country_inside_a_longer_word_is_not_the_country(self) -> None:
        # « Île-de-France » names a region: the country chip stays.
        chips = self._chips("12 rue de Rivoli, 75001 Paris, Île-de-France", postal_code="75001")
        assert any("France" in chip for chip in chips)
        assert not any("75001" in chip for chip in chips)
