"""Three-hour forecast blocks: what happens WITHIN a block is never sampled away.

The 3-hour forecast was a sample of every third hour: a shower at 13:00 fell
between the 12:00 and 15:00 samples and the forecast said « dry ». A block now
aggregates its three hours — the most severe condition, the highest chances,
the summed amounts, the strongest wind — and a block covers exactly three
hours, never a trailing fragment that would misstate its accumulation.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.domains.connectors.clients.weather_normalization import (
    dominant_condition,
    three_hour_blocks,
)

pytestmark = pytest.mark.unit


def _hour(
    dt: int,
    main: str = "Clouds",
    *,
    temp: float = 10.0,
    pop: float | None = None,
    thunder: float | None = None,
    rain: float | None = None,
    snow: float | None = None,
    speed: float | None = None,
    gust: float | None = None,
    uvi: float | None = None,
    visibility: int | None = None,
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "dt": dt,
        "main": {"temp": temp, "feels_like": temp - 1},
        "weather": [{"id": 0, "main": main, "description": main.lower(), "icon": "04d"}],
        "wind": {},
    }
    if pop is not None:
        entry["pop"] = pop
    if thunder is not None:
        entry["thunder_pop"] = thunder
    if rain is not None:
        entry["rain"] = {"1h": rain}
    if snow is not None:
        entry["snow"] = {"1h": snow}
    if speed is not None:
        entry["wind"]["speed"] = speed
    if gust is not None:
        entry["wind"]["gust"] = gust
    if uvi is not None:
        entry["uvi"] = uvi
    if visibility is not None:
        entry["visibility"] = visibility
    return entry


class TestThreeHourBlocks:
    def test_a_shower_between_two_samples_is_kept(self) -> None:
        hours = [
            _hour(0, "Clouds", pop=0.1, rain=0.0),
            _hour(3600, "Rain", pop=0.8, rain=2.5),
            _hour(7200, "Clouds", pop=0.2, rain=0.5),
        ]

        [block] = three_hour_blocks(hours)

        assert block["weather"][0]["main"] == "Rain"
        assert block["pop"] == 0.8
        assert block["rain"] == {"3h": 3.0}

    def test_the_block_starts_at_its_first_hour_with_that_hour_s_temperature(self) -> None:
        hours = [_hour(0, temp=8.0), _hour(3600, temp=11.0), _hour(7200, temp=12.0)]

        [block] = three_hour_blocks(hours)

        assert block["dt"] == 0
        assert block["main"]["temp"] == 8.0

    def test_wind_thunder_uv_and_visibility_take_the_block_s_worst(self) -> None:
        hours = [
            _hour(0, speed=3.0, gust=8.0, thunder=0.05, uvi=1, visibility=10000),
            _hour(3600, speed=6.0, gust=14.0, thunder=0.4, uvi=3, visibility=2000),
            _hour(7200, speed=4.0, gust=9.0, thunder=0.1, uvi=2, visibility=8000),
        ]

        [block] = three_hour_blocks(hours)

        assert block["wind"]["speed"] == 6.0 and block["wind"]["gust"] == 14.0
        assert block["thunder_pop"] == 0.4
        assert block["uvi"] == 3
        assert block["visibility"] == 2000

    def test_a_measure_no_hour_supplied_stays_absent(self) -> None:
        [block] = three_hour_blocks([_hour(0), _hour(3600), _hour(7200)])

        assert not {"pop", "thunder_pop", "rain", "snow", "uvi", "visibility"} & set(block)
        assert block["wind"] == {}

    def test_a_trailing_fragment_is_no_block(self) -> None:
        hours = [_hour(hour * 3600) for hour in range(7)]

        blocks = three_hour_blocks(hours)

        assert [block["dt"] for block in blocks] == [0, 3 * 3600]

    def test_the_source_hours_are_not_rewritten(self) -> None:
        hours = [_hour(0, "Clouds"), _hour(3600, "Rain", rain=1.0), _hour(7200, "Clouds")]

        three_hour_blocks(hours)

        assert hours[0]["weather"][0]["main"] == "Clouds"
        assert "rain" not in hours[0]


class TestDominantCondition:
    def test_the_most_severe_wins(self) -> None:
        assert dominant_condition(["Clear", "Clear", "Clear", "Thunderstorm"]) == "Thunderstorm"

    def test_a_tie_goes_to_the_most_frequent(self) -> None:
        assert dominant_condition(["Mist", "Fog", "Fog"]) == "Fog"

    def test_nothing_is_unknown(self) -> None:
        assert dominant_condition([]) == "Unknown"
