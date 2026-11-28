"""The weather alert rules and the authorities' alerts, evaluated without network or clock.

A rule is met by the FIRST qualifying reading of its window and keyed once per
place and local day; an official alert reaches the person's level and is keyed on
its publisher, event, level and local start day, never on the provider's id.
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from src.domains.weather_alerts.evaluator import (
    OfficialTrigger,
    RuleTrigger,
    RuleView,
    evaluate_official,
    evaluate_rules,
    passes_quiet_hours,
    rule_dedup_key,
    rules_for_place,
)
from src.domains.weather_alerts.readings import Reading
from src.domains.weather_alerts.vocabulary import (
    AlertMetric,
    AlertOperator,
    AlertPlace,
    AlertSeverity,
    AlertWindow,
    OfficialLevel,
)

pytestmark = pytest.mark.unit

PARIS = ZoneInfo("Europe/Paris")
#: Friday 2026-11-20, 18:30 in Paris.
NOW = datetime(2026, 11, 20, 17, 30, tzinfo=UTC)


def rule(
    *,
    metric: AlertMetric = AlertMetric.TEMPERATURE,
    operator: AlertOperator = AlertOperator.AT_MOST,
    threshold: float = 2.0,
    window: AlertWindow = AlertWindow.NEXT_24H,
    place: AlertPlace = AlertPlace.EVERYWHERE,
    severity: AlertSeverity = AlertSeverity.WARNING,
) -> RuleView:
    return RuleView(uuid4(), metric, operator, threshold, window, place, severity)


def hour(offset: int, **values: float) -> Reading:
    return Reading(
        at=NOW.replace(minute=0) + timedelta(hours=offset),
        values={AlertMetric(key): value for key, value in values.items()},
    )


def run(
    rules: list[RuleView],
    place: AlertPlace = AlertPlace.POSITION,
    *,
    now_reading: Reading | None = None,
    hours: list[Reading] | None = None,
) -> list[RuleTrigger]:
    return evaluate_rules(
        rules, place, now_reading=now_reading, hours=hours or [], now=NOW, zone=PARIS
    )


class TestRules:
    def test_a_rule_is_met_at_its_first_qualifying_hour(self) -> None:
        frost = rule()
        hours = [hour(1, temperature=5), hour(10, temperature=1.5), hour(12, temperature=-1)]
        [trigger] = run([frost], hours=hours)
        assert trigger.observed == 1.5
        assert trigger.at == hours[1].at
        # 04:00 on Saturday in Paris: keyed on the day the frost is MET.
        assert trigger.dedup_key == f"rule:{frost.id}:position:2026-11-21"

    def test_the_same_frost_seen_by_two_sweeps_has_one_key(self) -> None:
        frost = rule()
        first = run([frost], hours=[hour(10, temperature=1)])
        later = evaluate_rules(
            [frost],
            AlertPlace.POSITION,
            now_reading=None,
            hours=[hour(10, temperature=0.5)],
            now=NOW + timedelta(hours=5),
            zone=PARIS,
        )
        assert first[0].dedup_key == later[0].dedup_key

    @pytest.mark.parametrize(
        ("operator", "value", "met"),
        [
            (AlertOperator.AT_LEAST, 60.0, True),
            (AlertOperator.AT_LEAST, 59.9, False),
            (AlertOperator.AT_MOST, 60.0, True),
            (AlertOperator.AT_MOST, 60.1, False),
        ],
    )
    def test_both_bounds_are_included(
        self, operator: AlertOperator, value: float, met: bool
    ) -> None:
        rain = rule(metric=AlertMetric.PRECIPITATION_PROBABILITY, operator=operator, threshold=60.0)
        assert bool(run([rain], hours=[hour(2, precipitation_probability=value)])) is met

    def test_a_now_rule_reads_the_current_conditions_only(self) -> None:
        uv = rule(
            metric=AlertMetric.UV_INDEX,
            operator=AlertOperator.AT_LEAST,
            threshold=6,
            window=AlertWindow.NOW,
        )
        later = [hour(3, uv_index=8)]
        assert run([uv], hours=later) == []
        now_reading = Reading(at=NOW, values={AlertMetric.UV_INDEX: 7})
        [trigger] = run([uv], now_reading=now_reading, hours=later)
        assert (trigger.observed, trigger.at) == (7, NOW)

    def test_a_reading_beyond_24_hours_or_long_past_never_meets(self) -> None:
        frost = rule()
        assert run([frost], hours=[hour(25, temperature=-5), hour(-3, temperature=-5)]) == []
        # The hour under way (started before now) still counts.
        assert run([frost], hours=[hour(0, temperature=-1)])

    def test_a_missing_measure_never_meets_even_an_at_most_rule(self) -> None:
        clear = rule(metric=AlertMetric.CLOUD_COVER, threshold=20)
        assert run([clear], hours=[hour(2, temperature=1)]) == []

    @pytest.mark.parametrize(
        ("rule_place", "place", "at_home", "watched"),
        [
            (AlertPlace.EVERYWHERE, AlertPlace.POSITION, False, True),
            (AlertPlace.EVERYWHERE, AlertPlace.HOME, False, True),
            (AlertPlace.HOME, AlertPlace.POSITION, False, False),
            (AlertPlace.HOME, AlertPlace.HOME, False, True),
            (AlertPlace.POSITION, AlertPlace.HOME, False, False),
            # At home, home's reading answers the position's rules (once, as home).
            (AlertPlace.POSITION, AlertPlace.HOME, True, True),
            (AlertPlace.EVERYWHERE, AlertPlace.HOME, True, True),
        ],
    )
    def test_a_place_is_evaluated_against_the_rules_watching_it(
        self, rule_place: AlertPlace, place: AlertPlace, at_home: bool, watched: bool
    ) -> None:
        frost = rule(place=rule_place)
        assert bool(rules_for_place([frost], place, position_at_home=at_home)) is watched

    def test_the_key_names_the_place(self) -> None:
        rule_id = uuid4()
        at = NOW + timedelta(hours=2)
        assert rule_dedup_key(rule_id, AlertPlace.HOME, at, PARIS) != rule_dedup_key(
            rule_id, AlertPlace.POSITION, at, PARIS
        )


def official(**overrides: object) -> dict[str, object]:
    return {
        "title": "Vigilance orange vent violent",
        "severity": "SEVERE",
        "event_type": "WIND",
        "start": int((NOW - timedelta(hours=10)).timestamp()),
        "end": int((NOW + timedelta(hours=12)).timestamp()),
        "publisher": "Météo-France",
        "source_name": "Météo-France",
        "id": "provider-id-1",
        **overrides,
    }


class TestOfficial:
    @pytest.mark.parametrize(
        ("severity", "level", "notified"),
        [
            ("SEVERE", OfficialLevel.SEVERE, True),
            ("EXTREME", OfficialLevel.SEVERE, True),
            ("MODERATE", OfficialLevel.SEVERE, False),
            ("MINOR", OfficialLevel.MINOR, True),
            ("UNKNOWN", OfficialLevel.MINOR, False),
            ("EXTREME", OfficialLevel.OFF, False),
        ],
    )
    def test_an_alert_is_notified_from_the_persons_level(
        self, severity: str, level: OfficialLevel, notified: bool
    ) -> None:
        triggers = evaluate_official(
            [official(severity=severity)], AlertPlace.HOME, level=level, now=NOW, zone=PARIS
        )
        assert bool(triggers) is notified

    def test_a_reissued_alert_keeps_its_key_and_two_places_share_it(self) -> None:
        first = evaluate_official(
            [official()], AlertPlace.POSITION, level=OfficialLevel.MINOR, now=NOW, zone=PARIS
        )
        reissued = evaluate_official(
            [official(id="provider-id-2")],
            AlertPlace.HOME,
            level=OfficialLevel.MINOR,
            now=NOW,
            zone=PARIS,
        )
        assert first[0].dedup_key == reissued[0].dedup_key
        assert "provider-id" not in first[0].dedup_key
        assert first[0].dedup_key == "official:météo-france:wind:severe:2026-11-20"

    def test_an_alert_already_over_is_not_notified(self) -> None:
        over = official(end=int((NOW - timedelta(minutes=1)).timestamp()))
        assert (
            evaluate_official(
                [over], AlertPlace.HOME, level=OfficialLevel.MINOR, now=NOW, zone=PARIS
            )
            == []
        )


class TestQuietHours:
    def test_only_a_critical_rule_or_an_extreme_alert_passes(self) -> None:
        def rule_trigger(severity: AlertSeverity) -> RuleTrigger:
            return RuleTrigger(rule(severity=severity), AlertPlace.HOME, 0.0, NOW, "k")

        assert passes_quiet_hours(rule_trigger(AlertSeverity.CRITICAL))
        assert not passes_quiet_hours(rule_trigger(AlertSeverity.WARNING))
        assert not passes_quiet_hours(rule_trigger(AlertSeverity.INFO))
        assert passes_quiet_hours(
            OfficialTrigger(official(severity="EXTREME"), AlertPlace.HOME, "k")
        )
        assert not passes_quiet_hours(
            OfficialTrigger(official(severity="SEVERE"), AlertPlace.HOME, "k")
        )
