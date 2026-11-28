"""Which rules a place's weather meets, and which official alerts reach the person's level.

Pure: no database, no network, no clock but the one given. A rule is met by the
FIRST reading that satisfies it within its window (now, or the forecast hours of
the next 24 hours); a trigger names that instant and that value. Each trigger
carries the key it is notified under at most once: a rule, a place and the local
DAY of the instant met (a frost rule warns once for tomorrow morning, however many
sweeps see it coming); an official alert, its publisher, event, level and local
start day — never the provider's id, which changes at every reissue (measured
2026-11-20).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
from uuid import UUID

from src.domains.weather_alerts.readings import Reading
from src.domains.weather_alerts.vocabulary import (
    AlertMetric,
    AlertOperator,
    AlertPlace,
    AlertSeverity,
    AlertWindow,
    OfficialLevel,
    official_level_reached,
)

#: How far ahead a ``next_24h`` rule looks, from the evaluation instant.
NEXT_24H = timedelta(hours=24)

#: A person's places a sweep reads; ``all`` is a rule's choice, never a place.
WATCHED_PLACES: tuple[AlertPlace, ...] = (AlertPlace.POSITION, AlertPlace.HOME)


@dataclass(frozen=True, slots=True)
class RuleView:
    """What the evaluator reads of a stored rule."""

    id: UUID
    metric: AlertMetric
    operator: AlertOperator
    threshold: float
    window: AlertWindow
    place: AlertPlace
    severity: AlertSeverity


@dataclass(frozen=True, slots=True)
class RuleTrigger:
    """A rule a place's weather meets.

    Attributes:
        rule: The rule met.
        place: The place whose weather met it.
        observed: The value that met it, in the rule's unit.
        at: The instant of that value (the observation, or the forecast hour).
        dedup_key: The key it is notified under at most once.
    """

    rule: RuleView
    place: AlertPlace
    observed: float
    at: datetime
    dedup_key: str


@dataclass(frozen=True, slots=True)
class OfficialTrigger:
    """An authority's alert that reaches the person's level.

    Attributes:
        alert: The alert as the reading states it (``title``, ``severity``,
            ``event_type``, ``source_name``, ``start``/``end`` epochs).
        place: The place it was read for.
        dedup_key: The key it is notified under at most once.
    """

    alert: Mapping[str, object]
    place: AlertPlace
    dedup_key: str


def _met(value: float, rule: RuleView) -> bool:
    if rule.operator is AlertOperator.AT_LEAST:
        return value >= rule.threshold
    return value <= rule.threshold


def watches(rule: RuleView, place: AlertPlace) -> bool:
    """Whether a rule watches a place (``all`` watches every place)."""
    return rule.place is AlertPlace.EVERYWHERE or rule.place is place


def rules_for_place(
    rules: Sequence[RuleView], place: AlertPlace, *, position_at_home: bool
) -> list[RuleView]:
    """The rules a place's reading is evaluated against.

    Args:
        rules: The person's enabled rules.
        place: The place read.
        position_at_home: Whether the person's position IS their home (not shared,
            stale, or within the « same place » distance): then home's reading
            answers the position's rules too, once, under the home's name.

    Returns:
        The rules watching the place, in their order.
    """
    return [
        rule
        for rule in rules
        if watches(rule, place)
        or (position_at_home and place is AlertPlace.HOME and rule.place is AlertPlace.POSITION)
    ]


def _first_met(rule: RuleView, readings: Iterable[Reading]) -> Reading | None:
    for reading in readings:
        value = reading.values.get(rule.metric)
        if value is not None and _met(value, rule):
            return reading
    return None


def rule_dedup_key(rule_id: UUID, place: AlertPlace, at: datetime, zone: tzinfo) -> str:
    """The key a rule's trigger is notified under: once per place and local day met."""
    return f"rule:{rule_id}:{place.value}:{at.astimezone(zone).date().isoformat()}"


def evaluate_rules(
    rules: Sequence[RuleView],
    place: AlertPlace,
    *,
    now_reading: Reading | None,
    hours: Sequence[Reading],
    now: datetime,
    zone: tzinfo,
) -> list[RuleTrigger]:
    """The rules a place's weather meets, each at its first qualifying instant.

    Args:
        rules: The rules to evaluate at this place (:func:`rules_for_place`).
        place: The place read (``position`` or ``home``).
        now_reading: Its current conditions, when a ``now`` rule asked for them.
        hours: Its forecast hours, when a ``next_24h`` rule asked for them.
        now: The evaluation instant (aware).
        zone: The person's zone: the local day a trigger is keyed on.

    Returns:
        One trigger per rule met, in the rules' order.
    """
    ahead = [reading for reading in hours if now - timedelta(hours=1) < reading.at < now + NEXT_24H]
    triggers: list[RuleTrigger] = []
    for rule in rules:
        candidates: list[Reading] = [now_reading] if now_reading is not None else []
        if rule.window is AlertWindow.NEXT_24H:
            candidates += ahead
        reading = _first_met(rule, candidates)
        if reading is None:
            continue
        triggers.append(
            RuleTrigger(
                rule=rule,
                place=place,
                observed=reading.values[rule.metric],
                at=reading.at,
                dedup_key=rule_dedup_key(rule.id, place, reading.at, zone),
            )
        )
    return triggers


def official_dedup_key(alert: Mapping[str, object], zone: tzinfo, fallback_day: str) -> str:
    """Publisher, event, level and local start day: one notification per reissued alert."""
    start = alert.get("start")
    day = fallback_day
    if isinstance(start, int) and not isinstance(start, bool):
        day = datetime.fromtimestamp(start, zone).date().isoformat()
    parts = (
        str(alert.get("publisher") or alert.get("source_name") or "").strip().casefold(),
        str(alert.get("event_type") or "").strip().casefold(),
        str(alert.get("severity") or "").strip().casefold(),
        day,
    )
    return "official:" + ":".join(parts)


def evaluate_official(
    alerts: Iterable[Mapping[str, object]],
    place: AlertPlace,
    *,
    level: OfficialLevel,
    now: datetime,
    zone: tzinfo,
) -> list[OfficialTrigger]:
    """The authorities' alerts at or above the person's level, still in force or announced.

    Args:
        alerts: The alerts read for the place (``connectors.official_alerts``).
        place: The place read.
        level: The person's level (``off``: none).
        now: The evaluation instant: an alert already over is not notified.
        zone: The person's zone (the local start day of the key).

    Returns:
        One trigger per qualifying alert, keyed independently of the place, so the
        same alert read at the position and at home is notified once.
    """
    today = now.astimezone(zone).date().isoformat()
    epoch = int(now.timestamp())
    triggers: list[OfficialTrigger] = []
    for alert in alerts:
        end = alert.get("end")
        if isinstance(end, int) and not isinstance(end, bool) and end <= epoch:
            continue
        if not official_level_reached(str(alert.get("severity") or ""), level):
            continue
        triggers.append(
            OfficialTrigger(
                alert=alert, place=place, dedup_key=official_dedup_key(alert, zone, today)
            )
        )
    return triggers


def passes_quiet_hours(trigger: RuleTrigger | OfficialTrigger) -> bool:
    """Whether a trigger is notified even inside the person's quiet hours.

    A CRITICAL rule and an EXTREME official alert do (owner decision 2026-11-20);
    everything else waits for the window, where it is evaluated again.
    """
    if isinstance(trigger, RuleTrigger):
        return trigger.rule.severity is AlertSeverity.CRITICAL
    return str(trigger.alert.get("severity") or "").upper() == "EXTREME"
