"""Official weather alerts, read from Google's publicAlerts.

The fixture is the shape the provider answered for Paris on 2026-11-20 (a
Météo-France yellow wind warning relayed through MeteoAlarm), its polygon
replaced by a stand-in: the polygon (up to 21 KB measured) never leaves the
normalizer.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import UTC, datetime
from typing import Any

import pytest

from src.domains.connectors.clients.google_weather_alerts import (
    PublicAlertSeverity,
    active_alerts,
    not_covered,
    public_alert,
    public_alerts,
)

pytestmark = pytest.mark.unit

_START = int(datetime(2026, 11, 20, 5, tzinfo=UTC).timestamp())
_END = int(datetime(2026, 11, 20, 23, tzinfo=UTC).timestamp())

#: One ``weatherAlerts`` entry as the provider answered it.
_ALERT: dict[str, Any] = {
    "alertId": "2.49.0.0.250.0.FR.20261120060046.958021",
    "alertTitle": {"text": "Vigilance modérée vent", "languageCode": "fr"},
    "eventType": "WIND",
    "areaName": "Calvados; Paris; Hauts-de-Seine",
    "instruction": [
        "Soyez attentifs si vous pratiquez des activités sensibles au risque météorologique."
    ],
    "safetyRecommendations": [],
    "timezoneOffset": "3600s",
    "dataSource": {
        "publisher": "METEO_ALARM_FR",
        "name": "Météo-France",
        "authorityUri": "http://www.meteofrance.com/accueil",
    },
    "polygon": '{"type":"Polygon","coordinates":[[[2.2,48.8],[2.4,48.8],[2.3,48.9],[2.2,48.8]]]}',
    "description": "Des phénomènes habituels dans la région mais occasionnellement dangereux.",
    "severity": "MODERATE",
    "certainty": "LIKELY",
    "urgency": "FUTURE",
    "startTime": "2026-11-20T05:00:00Z",
    "expirationTime": "2026-11-20T23:00:00Z",
}


class TestPublicAlert:
    def test_the_alert_is_read_without_its_polygon(self) -> None:
        alert = public_alert(_ALERT)

        assert alert == {
            "id": "2.49.0.0.250.0.FR.20261120060046.958021",
            "title": "Vigilance modérée vent",
            "event_type": "WIND",
            "severity": "MODERATE",
            "certainty": "LIKELY",
            "urgency": "FUTURE",
            "area": "Calvados; Paris; Hauts-de-Seine",
            "description": "Des phénomènes habituels dans la région mais occasionnellement dangereux.",
            "instructions": [
                "Soyez attentifs si vous pratiquez des activités sensibles au risque météorologique."
            ],
            "start": _START,
            "end": _END,
            "utc_offset_seconds": 3600,
            "publisher": "METEO_ALARM_FR",
            "source_name": "Météo-France",
            "source_url": "http://www.meteofrance.com/accueil",
        }

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("EXTREME", PublicAlertSeverity.EXTREME),
            ("SEVERE", PublicAlertSeverity.SEVERE),
            ("MINOR", PublicAlertSeverity.MINOR),
            ("SEVERITY_UNKNOWN", PublicAlertSeverity.UNKNOWN),
            ("A_FUTURE_LEVEL", PublicAlertSeverity.UNKNOWN),
            (None, PublicAlertSeverity.UNKNOWN),
        ],
    )
    def test_the_severity_is_one_closed_vocabulary(
        self, raw: str | None, expected: PublicAlertSeverity
    ) -> None:
        alert = public_alert({**_ALERT, "severity": raw})

        assert alert is not None and alert["severity"] == expected

    def test_an_alert_with_no_end_runs_until_the_authority_lifts_it(self) -> None:
        raw = deepcopy(_ALERT)
        raw["expirationTime"] = None

        alert = public_alert(raw)

        assert alert is not None and alert["end"] is None

    @pytest.mark.parametrize("missing", ["alertId", "startTime"])
    def test_an_alert_without_an_id_or_a_start_is_left_out(self, missing: str) -> None:
        raw = deepcopy(_ALERT)
        del raw[missing]

        assert public_alert(raw) is None

    def test_safety_recommendations_join_the_instructions(self) -> None:
        raw = deepcopy(_ALERT)
        raw["safetyRecommendations"] = [
            {"directive": "Rentrez les objets", "subtext": "susceptibles d'être emportés"},
            {"directive": "Évitez les bords de mer"},
            {"subtext": "a subtext alone says nothing to do"},
        ]

        alert = public_alert(raw)

        assert alert is not None
        assert alert["instructions"][1:] == [
            "Rentrez les objets — susceptibles d'être emportés",
            "Évitez les bords de mer",
        ]

    def test_an_unspecified_event_type_is_empty(self) -> None:
        alert = public_alert({**_ALERT, "eventType": "EVENT_TYPE_UNSPECIFIED"})

        assert alert is not None and alert["event_type"] == ""

    @pytest.mark.parametrize("offset", ["3600", "abc", None, 3600])
    def test_an_unreadable_offset_is_none(self, offset: object) -> None:
        alert = public_alert({**_ALERT, "timezoneOffset": offset})

        assert alert is not None and alert["utc_offset_seconds"] is None


class TestPublicAlerts:
    def test_the_answer_states_coverage_region_and_cut(self) -> None:
        answer = public_alerts(
            {"weatherAlerts": [_ALERT], "regionCode": "FR", "nextPageToken": "abc"}
        )

        assert answer["covered"] is True
        assert answer["region"] == "FR"
        assert answer["truncated"] is True
        assert [alert["id"] for alert in answer["alerts"]] == [_ALERT["alertId"]]

    def test_a_point_the_provider_does_not_cover_says_so(self) -> None:
        """« Not covered » is neither « no alert » nor « could not look »."""
        assert not_covered() == {"covered": False, "region": None, "alerts": [], "truncated": False}

    def test_an_empty_page_token_is_no_cut(self) -> None:
        answer = public_alerts({"weatherAlerts": [], "regionCode": "US", "nextPageToken": ""})

        assert answer == {"covered": True, "region": "US", "alerts": [], "truncated": False}

    def test_the_most_severe_alert_comes_first(self) -> None:
        minor = {**_ALERT, "alertId": "minor", "severity": "MINOR"}
        extreme = {**_ALERT, "alertId": "extreme", "severity": "EXTREME"}
        later = {**_ALERT, "alertId": "later", "severity": "EXTREME"}
        later["startTime"] = "2026-11-20T08:00:00Z"

        answer = public_alerts({"weatherAlerts": [minor, later, extreme]})

        assert [alert["id"] for alert in answer["alerts"]] == ["extreme", "later", "minor"]


class TestActiveAlerts:
    def test_an_expired_alert_is_dropped_at_read_time(self) -> None:
        answer = public_alerts({"weatherAlerts": [_ALERT], "regionCode": "FR"})

        assert active_alerts(answer, now=_END - 1)["alerts"]
        assert active_alerts(answer, now=_END)["alerts"] == []

    def test_an_alert_with_no_end_stays_active(self) -> None:
        answer = public_alerts({"weatherAlerts": [{**_ALERT, "expirationTime": None}]})

        assert active_alerts(answer, now=_END + 86400)["alerts"]

    def test_an_upcoming_alert_stays_listed(self) -> None:
        answer = public_alerts({"weatherAlerts": [_ALERT]})

        assert active_alerts(answer, now=_START - 3600)["alerts"]
