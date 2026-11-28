"""The authorities' alerts at the head of a weather card.

The level is named in the reader's language, the period read on the reader's
clock at render time (the display's one clock, pinned here), the source a link
only when it is a web address; a failed read is said, « no alert » is silence.
"""

from collections.abc import Iterator
from datetime import UTC, datetime, tzinfo
from unittest.mock import patch

import pytest
from bs4 import BeautifulSoup

from src.core.i18n_cards import card_label
from src.domains.agents.display.components.base import RenderContext
from src.domains.agents.display.components.weather_alerts_banner import official_alerts_banner
from src.domains.agents.display.components.weather_card import WeatherCard

pytestmark = pytest.mark.unit

LANGUAGES = ["en", "fr", "de", "es", "it", "zh-CN"]
#: Friday 2026-11-20, 18:30 in Paris.
NOW = datetime(2026, 11, 20, 17, 30, tzinfo=UTC)


@pytest.fixture(autouse=True)
def pinned_clock() -> Iterator[None]:
    def now(tz: tzinfo) -> datetime:
        return NOW.astimezone(tz)

    with patch("src.domains.agents.display.components.base.display_now", side_effect=now):
        yield


def alert(**overrides: object) -> dict[str, object]:
    return {
        "title": "Vigilance orange vent violent",
        "severity": "SEVERE",
        "event": "WIND",
        "starts": "2026-11-20T06:00+01:00",
        "ends": "2026-11-20T23:00+01:00",
        "source": "Météo-France",
        "source_url": "https://vigilance.meteofrance.fr/",
        **overrides,
    }


def banner(alerts: list[dict[str, object]], language: str = "fr", **extra: object) -> BeautifulSoup:
    ctx = RenderContext(language=language, timezone="Europe/Paris")
    value = {"status": "used", "alerts": alerts, **extra}
    return BeautifulSoup(official_alerts_banner(value, ctx), "html.parser")


@pytest.mark.parametrize("language", LANGUAGES)
def test_an_alert_in_force_names_its_level_title_end_and_source(language: str) -> None:
    soup = banner([alert()], language)
    section = soup.select_one("div.lia-weather-alerts")
    assert section is not None
    # A named region: the chat's sanitizer keeps `aria-label` on a `div` region only.
    assert (section["role"], section["aria-label"]) == (
        "region",
        card_label("weather_alerts", language),
    )
    item = section.select_one("li.lia-weather-alert")
    assert "lia-weather-alert--severe" in item["class"]
    assert item.select_one(".lia-weather-alert__level").get_text() == card_label(
        "weather_alert_severe", language
    )
    assert (
        item.select_one(".lia-weather-alert__title").get_text() == "Vigilance orange vent violent"
    )
    period = item.select_one(".lia-weather-alert__period").get_text()
    assert period.startswith(card_label("weather_alert_until", language))
    link = item.select_one(".lia-weather-alert__source a")
    assert link["href"] == "https://vigilance.meteofrance.fr/"
    assert link.get_text() == "Météo-France"


def test_the_end_reads_as_a_time_today_and_as_a_weekday_and_time_beyond() -> None:
    today = banner([alert()]).select_one(".lia-weather-alert__period").get_text()
    assert today == "Jusqu'à 23:00"
    tomorrow = banner([alert(ends="2026-11-21T06:00+01:00")])
    assert tomorrow.select_one(".lia-weather-alert__period").get_text() == "Jusqu'à Sam 06:00"


def test_an_announced_alert_reads_from_its_start() -> None:
    soup = banner([alert(starts="2026-11-21T21:00+01:00", ends="2026-11-22T06:00+01:00")])
    assert soup.select_one(".lia-weather-alert__period").get_text() == "À partir de Sam 21:00"


def test_an_alert_whose_end_has_passed_is_not_shown() -> None:
    soup = banner([alert(ends="2026-11-20T12:00+01:00"), alert(title="Still on")])
    titles = [node.get_text() for node in soup.select(".lia-weather-alert__title")]
    assert titles == ["Still on"]
    ctx = RenderContext(language="fr", timezone="Europe/Paris")
    over = {"status": "used", "alerts": [alert(ends="2026-11-20T12:00+01:00")]}
    assert official_alerts_banner(over, ctx) == ""


def test_an_unknown_zone_keeps_the_alert_and_states_no_period() -> None:
    ctx = RenderContext(language="fr", timezone="Mars/Olympus")
    soup = BeautifulSoup(
        official_alerts_banner({"status": "used", "alerts": [alert()]}, ctx), "html.parser"
    )
    assert soup.select_one(".lia-weather-alert__title") is not None
    assert soup.select_one(".lia-weather-alert__period") is None


def test_an_alert_in_force_with_no_end_states_no_period() -> None:
    soup = banner([alert(ends="")])
    assert soup.select_one(".lia-weather-alert__period") is None


@pytest.mark.parametrize(
    ("severity", "level", "label"),
    [
        ("EXTREME", "EXTREME", "weather_alert_extreme"),
        ("moderate", "MODERATE", "weather_alert_moderate"),
        ("MINOR", "MINOR", "weather_alert_minor"),
        ("SEVERITY_UNSPECIFIED", "UNKNOWN", "weather_alert_unknown"),
        ("", "UNKNOWN", "weather_alert_unknown"),
    ],
)
def test_every_level_is_named_and_an_unknown_one_says_so(
    severity: str, level: str, label: str
) -> None:
    item = banner([alert(severity=severity)]).select_one("li.lia-weather-alert")
    assert f"lia-weather-alert--{level.lower()}" in item["class"]
    assert item.select_one(".lia-weather-alert__level").get_text() == card_label(label, "fr")


@pytest.mark.parametrize("url", ["javascript:alert(1)", "ftp://example.org", "www.meteo.fr", ""])
def test_a_source_that_is_not_a_web_address_is_never_a_link(url: str) -> None:
    item = banner([alert(source_url=url)]).select_one("li.lia-weather-alert")
    assert item.select_one("a") is None
    assert "Météo-France" in item.select_one(".lia-weather-alert__source").get_text()


@pytest.mark.parametrize(
    ("url", "shown"),
    [
        ("", None),
        ("javascript:alert(1)", None),
        ("https://meteo.example/", "https://meteo.example/"),
    ],
)
def test_a_nameless_source_is_shown_by_its_address_only_when_it_is_a_link(
    url: str, shown: str | None
) -> None:
    item = banner([alert(source="", source_url=url)]).select_one("li.lia-weather-alert")
    source = item.select_one(".lia-weather-alert__source")
    if shown is None:
        assert source is None
    else:
        assert source.select_one("a").get_text() == shown


def test_the_authoritys_words_are_escaped() -> None:
    markup = str(banner([alert(title="<img src=x onerror=alert(1)>")]))
    assert "<img" not in markup
    assert "&lt;img" in markup


def test_a_cut_list_is_stated() -> None:
    soup = banner([alert()], truncated=True)
    assert soup.select_one(".lia-weather-alerts__note").get_text() == card_label(
        "weather_alerts_truncated", "fr"
    )
    assert banner([alert()]).select_one(".lia-weather-alerts__note") is None


def test_a_failed_read_is_said_and_no_alert_is_silence() -> None:
    ctx = RenderContext(language="fr", timezone="Europe/Paris")
    unavailable = official_alerts_banner({"status": "unavailable", "alerts": []}, ctx)
    assert card_label("weather_alerts_unavailable", "fr") in unavailable
    for status in ("empty", "not_covered", "used"):
        assert official_alerts_banner({"status": status, "alerts": []}, ctx) == ""


@pytest.mark.parametrize(
    "value",
    [None, [], "SEVERE", {"alerts": "x"}, {"alerts": [None, "x", {"severity": "EXTREME"}]}],
)
def test_a_malformed_reading_draws_nothing(value: object) -> None:
    assert official_alerts_banner(value, RenderContext(language="en")) == ""


def test_a_current_card_opens_on_its_alerts() -> None:
    data = {
        "location": "Lyon",
        "temperature": "9°C",
        "official_alerts": {"status": "used", "alerts": [alert()]},
    }
    soup = BeautifulSoup(
        WeatherCard().render(data, RenderContext(language="fr", timezone="Europe/Paris")),
        "html.parser",
    )
    card = soup.select_one(".lia-card.lia-weather")
    children = [child for child in card.children if getattr(child, "name", None)]
    assert children[0].name == "div"
    assert "lia-weather-alerts" in children[0]["class"]


def test_a_daily_series_states_its_first_days_alerts_once() -> None:
    days = [
        {
            "type": "forecast",
            "date": f"2026-11-{day}",
            "location": "Lyon",
            "temp_min": 4,
            "temp_max": 9,
            **({"official_alerts": {"status": "used", "alerts": [alert()]}} if day == 20 else {}),
        }
        for day in (20, 21, 22)
    ]
    data = {"type": "forecast", "location": "Lyon", "forecasts": days}
    soup = BeautifulSoup(
        WeatherCard().render(data, RenderContext(language="fr", timezone="Europe/Paris")),
        "html.parser",
    )
    assert len(soup.select("div.lia-weather-alerts")) == 1
    # Stated at the head of the series, never inside the first day's panel.
    assert soup.select_one(".lia-weather-slot .lia-weather-alerts") is None


def test_an_hourly_series_states_its_alerts_at_its_head() -> None:
    data = {
        "type": "hourly",
        "location": "Lyon",
        "hourly": [{"datetime_text": "2026-11-20 19:00:00", "temp": "9°C"}],
        "official_alerts": {"status": "used", "alerts": [alert(severity="EXTREME")]},
    }
    soup = BeautifulSoup(
        WeatherCard().render(data, RenderContext(language="fr", timezone="Europe/Paris")),
        "html.parser",
    )
    assert soup.select_one(".lia-weather-series").find_previous_sibling(
        "div", class_="lia-weather-alerts"
    )
