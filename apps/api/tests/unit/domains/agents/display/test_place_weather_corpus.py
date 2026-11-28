"""The place and weather cards the browser measures are the renderer's own.

`e2e/smoke/chat-place-weather-cards.spec.ts` proves, on this corpus, the place
photo's frame at every width, the title's edge (owner request 2026-11-18) and the
weather reading and its place standing as one centred pair (2026-11-20). Pinning it to the real renderer keeps a hand-written
browser fixture from proving a card the API no longer produces.
"""

import json
from pathlib import Path
from typing import Literal, TypedDict

import pytest

from src.domains.agents.display.components.base import RenderContext
from src.domains.agents.display.components.place_card import PlaceCard
from src.domains.agents.display.components.weather_card import WeatherCard

pytestmark = pytest.mark.unit


class _Case(TypedDict):
    id: str
    kind: Literal["place", "weather"]
    data: dict[str, object]
    html: str


CORPUS: list[_Case] = json.loads(
    Path(__file__).with_name("place_weather_corpus.json").read_text(encoding="utf-8")
)


@pytest.mark.parametrize("case", CORPUS, ids=lambda case: case["id"])
def test_the_corpus_is_what_the_renderer_draws(case: _Case) -> None:
    component = PlaceCard() if case["kind"] == "place" else WeatherCard()
    ctx = RenderContext(language="fr", timezone="Europe/Paris")
    assert component.render(case["data"], ctx) == case["html"]


def test_the_corpus_holds_what_the_browser_measures() -> None:
    by_id = {case["id"]: case["html"] for case in CORPUS}
    # A gallery standing beside its sheet; a weather reading and its place, with
    # no decorative sky beside them (owner request 2026-11-20).
    assert 'class="lia-place__photo lia-card-hero"' in by_id["place_photos"]
    assert 'class="lia-place__sheet"' in by_id["place_photos"]
    for case in ("weather_rain", "weather_night"):
        assert 'class="lia-weather__left"' in by_id[case]
        assert 'class="lia-weather__right"' in by_id[case]
        assert "lia-weather__scene" not in by_id[case]
