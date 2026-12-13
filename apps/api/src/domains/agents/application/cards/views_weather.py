"""The cards of the weather alert rule operations (ADR-410).

A rule reads as a person would say it: its name, its condition (« Température
≤ 0°C » — the measure, the comparison and the threshold with its unit, one
sentence worded by the weather domain's own vocabulary), when and where it is
checked, and how loud it warns. An update says what changes, never the rest.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from src.core.i18n_weather_alerts import format_value
from src.domains.agents.application.cards.checks import creates_its_own
from src.domains.agents.application.cards.engine import choice_words
from src.domains.agents.application.cards.model import (
    CardContext,
    Consequence,
    Fact,
    Kind,
    Nature,
    Show,
    View,
    said_when_false,
    said_when_it_is,
)
from src.domains.agents.display.icons import Icons
from src.domains.weather_alerts.vocabulary import (
    COMPARISON_SYMBOLS,
    METRIC_SPECS,
    AlertMetric,
    AlertOperator,
    AlertSeverity,
)

_FAMILY: Final = "weather_alert"

_CREATED: Final = "weather_alert_rule_to_create"
_EDITED: Final = "weather_alert_rule"
_REMOVED: Final = "weather_alert_rule_to_delete"

#: A rule's measures as the weather alerts settings name them (``setting_choices``):
#: the card speaks the screen's words, never a copy of them (ADR-410).
_METRIC_WORDS: Final = "weather_alerts.metric"


def _condition(rule: object, context: CardContext) -> str:
    """« Température ≤ 0°C »: the measure, the comparison, the threshold and its unit."""
    if not isinstance(rule, Mapping):
        raise ValueError("A weather rule card with no rule")
    metric, operator = AlertMetric(rule["metric"]), AlertOperator(rule["operator"])
    threshold = rule["threshold"]
    if isinstance(threshold, bool) or not isinstance(threshold, int | float):
        raise ValueError("A weather rule whose threshold is not a number")
    measure = choice_words(_METRIC_WORDS, metric.value, context)
    limit = format_value(threshold, METRIC_SPECS[metric].unit)
    return f"{measure} {COMPARISON_SYMBOLS[operator]} {limit}"


def _critical(path: str, *, changed_only: bool = False) -> Consequence:
    """A critical rule passes the quiet hours (``WeatherAlertRuleChanges.severity``)."""
    return Consequence(
        "card.note.critical_bypasses_quiet_hours",
        path,
        said_when_it_is(AlertSeverity.CRITICAL.value),
        Icons.WARNING,
        changed_only=changed_only,
    )


def _rule(root: str, moving: Show) -> tuple[Fact, ...]:
    """What a rule card says of one rule.

    Args:
        root: Path of the object holding the rule's fields.
        moving: When what is not its name is said: always for a rule to create
            or remove, on a change for one that stands.
    """
    return (
        Fact(f"{root}.name", "card.label.name"),
        Fact(
            root,
            "card.label.condition",
            Kind.OWN,
            moving,
            words=_condition,
            reads=("metric", "operator", "threshold"),
            icon=Icons.TEMPERATURE,
        ),
        Fact(
            f"{root}.window",
            "card.label.when",
            Kind.CHOICE,
            moving,
            choices="weather_alerts.window",
            icon=Icons.SCHEDULE,
        ),
        Fact(
            f"{root}.place",
            "card.label.where",
            Kind.CHOICE,
            moving,
            choices="weather_alerts.place",
            icon=Icons.LOCATION,
        ),
        Fact(
            f"{root}.severity",
            "card.label.severity",
            Kind.CHOICE,
            moving,
            choices="weather_alerts.severity",
            icon=Icons.WARNING,
        ),
    )


WEATHER_ALERT_VIEWS: Final[Mapping[str, View]] = {
    "weather_alert_rule.create": View(
        nature=Nature.CREATE,
        family=_FAMILY,
        facts=_rule(f"{_CREATED}.configuration", Show.ALWAYS),
        hidden={
            f"{_CREATED}.configuration.enabled": (
                "a new rule is active; one created paused earns a sentence instead"
            ),
        },
        consequences=(
            Consequence(
                "card.note.created_paused",
                f"{_CREATED}.configuration.enabled",
                said_when_false,
                Icons.WARNING,
            ),
            _critical(f"{_CREATED}.configuration.severity"),
        ),
        # The executor refuses a rule that is not the command's own (``weather_alerts``).
        consistent=creates_its_own(_CREATED),
    ),
    "weather_alert_rule.update": View(
        nature=Nature.UPDATE,
        family=_FAMILY,
        facts=(
            *_rule(_EDITED, Show.CHANGED),
            Fact(
                f"{_EDITED}.enabled",
                "card.label.status",
                Kind.CHOICE,
                Show.CHANGED,
                choices="activity",
            ),
        ),
        # Said when a rule BECOMES critical, never again of one that already was.
        consequences=(_critical(f"{_EDITED}.severity", changed_only=True),),
    ),
    "weather_alert_rule.delete": View(
        nature=Nature.DELETE,
        family=_FAMILY,
        facts=_rule(_REMOVED, Show.ALWAYS),
        consequences=(Consequence("card.note.alert_history_kept"),),
    ),
}
