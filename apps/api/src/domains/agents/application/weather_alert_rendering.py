"""What a weather alert rule's confirmation card says: the rule in words, never its JSON.

One line per rule — its name, then « measure ≥ threshold · when · where · severity »
— in the labels of the card's language (``WEATHER_ALERT_DRAFT_LABELS``). An update
shows the line before and after; a deletion says the history stays.
"""

from collections.abc import Callable

from src.core.i18n_weather_alerts import format_value
from src.domains.agents.application.draft_models import ApplicationActionDraftContent
from src.domains.agents.application.weather_alert_schemas import (
    WeatherAlertRuleConfiguration,
    WeatherAlertRuleCreatePatch,
    WeatherAlertRuleDeletePatch,
    WeatherAlertRuleUpdatePatch,
)
from src.domains.agents.drafts.card_spec import Note, PreviewLine, Row
from src.domains.weather_alerts.vocabulary import COMPARISON_SYMBOLS, METRIC_SPECS


def rule_line(rule: WeatherAlertRuleConfiguration, labels: dict[str, str]) -> str:
    """The rule in one line of words."""
    metric = labels[f"application_weather_alert_metric_{rule.metric.value}"]
    threshold = format_value(rule.threshold, METRIC_SPECS[rule.metric].unit)
    parts = [
        rule.name,
        f"{metric} {COMPARISON_SYMBOLS[rule.operator]} {threshold}",
        labels[f"application_weather_alert_window_{rule.window.value}"],
        labels[f"application_weather_alert_place_{rule.place.value}"],
        labels[f"application_weather_alert_severity_{rule.severity.value}"],
    ]
    if not rule.enabled:
        parts.append(labels["application_weather_alert_paused"])
    return " · ".join(parts)


def _expiry(
    draft: ApplicationActionDraftContent,
    labels: dict[str, str],
    format_dt: Callable[[str | None], str],
) -> Row:
    return Row(
        label=labels["application_expiry"],
        value=format_dt(draft.expires_at.isoformat()),
        key="date",
    )


def weather_alert_rule_creation_preview(
    draft: ApplicationActionDraftContent,
    labels: dict[str, str],
    format_dt: Callable[[str | None], str],
) -> list[PreviewLine]:
    """A rule to create, in words."""
    created = WeatherAlertRuleCreatePatch.model_validate(draft.intent).weather_alert_rule_to_create
    if draft.before != {"weather_alert_rule_to_create": None}:
        return [Note(text=labels["application_unavailable"])]
    return [
        Note(text=labels["application_weather_alert_rule_create_note"]),
        Row(
            label=labels["application_field_weather_alert_rule_to_create"],
            value=rule_line(created.configuration, labels),
            key="details",
        ),
        _expiry(draft, labels, format_dt),
    ]


def weather_alert_rule_update_preview(
    draft: ApplicationActionDraftContent,
    labels: dict[str, str],
    format_dt: Callable[[str | None], str],
) -> list[PreviewLine]:
    """A rule's line before and after the change."""
    after = WeatherAlertRuleUpdatePatch.model_validate(draft.intent).weather_alert_rule
    before = WeatherAlertRuleUpdatePatch.model_validate(
        {"weather_alert_rule": draft.before.get("weather_alert_rule")}
    ).weather_alert_rule
    return [
        Note(text=labels["application_weather_alert_rule_update_note"]),
        Row(
            label=labels["application_field_weather_alert_rule"],
            value=(
                f"{labels['application_before']}: {rule_line(before.configuration, labels)} → "
                f"{labels['application_after']}: {rule_line(after.configuration, labels)}"
            ),
            key="details",
        ),
        _expiry(draft, labels, format_dt),
    ]


def weather_alert_rule_removal_preview(
    draft: ApplicationActionDraftContent,
    labels: dict[str, str],
    format_dt: Callable[[str | None], str],
) -> list[PreviewLine]:
    """The rule to delete, in words; what it notified stays in the history."""
    removed = WeatherAlertRuleDeletePatch.model_validate(draft.intent).weather_alert_rule_to_delete
    return [
        Note(text=labels["application_weather_alert_rule_delete_note"]),
        Row(
            label=labels["application_field_weather_alert_rule_to_delete"],
            value=rule_line(removed.configuration, labels),
            key="details",
        ),
        _expiry(draft, labels, format_dt),
    ]


#: Every weather alert rule operation's preview, read by ``render_application_preview``.
WEATHER_ALERT_PREVIEWS: dict[
    str,
    Callable[
        [ApplicationActionDraftContent, dict[str, str], Callable[[str | None], str]],
        list[PreviewLine],
    ],
] = {
    "weather_alert_rule.create": weather_alert_rule_creation_preview,
    "weather_alert_rule.update": weather_alert_rule_update_preview,
    "weather_alert_rule.delete": weather_alert_rule_removal_preview,
}
