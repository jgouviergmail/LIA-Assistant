"""The assistant's weather alert operations, without a database.

What asks and what applies directly; which inputs a draft can never carry; what
a confirmation card says, in words, in every language the cards speak.
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import ValidationError

from src.core.i18n_drafts import get_draft_preview_labels
from src.core.i18n_types import Language
from src.domains.agents.application.action_preparation import build_action_content
from src.domains.agents.application.confirmation_policy import requires_confirmation
from src.domains.agents.application.draft_rendering import render_application_preview
from src.domains.agents.application.weather_alert_rendering import rule_line
from src.domains.agents.application.weather_alert_schemas import (
    WeatherAlertPreferencesPatch,
    WeatherAlertRuleChanges,
    WeatherAlertRuleConfiguration,
    WeatherAlertRuleCreatePatch,
    WeatherAlertRuleCreation,
    WeatherAlertRuleDeletePatch,
    WeatherAlertRuleSnapshot,
    WeatherAlertRuleUpdatePatch,
)
from src.domains.agents.application.weather_alert_spec import (
    WEATHER_ALERT_RULE_CREATE_OPERATION,
    WEATHER_ALERT_RULE_DELETE_OPERATION,
    WEATHER_ALERT_RULE_UPDATE_OPERATION,
)
from src.domains.agents.drafts.card_spec import Note, Row
from src.domains.weather_alerts.vocabulary import (
    METRIC_SPECS,
    AlertMetric,
    AlertPlace,
    AlertSeverity,
    AlertWindow,
)

pytestmark = pytest.mark.unit

LANGUAGES: tuple[Language, ...] = ("fr", "en", "es", "de", "it", "zh-CN")


def _frost(**overrides: object) -> WeatherAlertRuleConfiguration:
    values: dict[str, object] = {
        "name": "Gel matinal",
        "metric": "temperature",
        "operator": "lte",
        "threshold": 0.0,
        "window": "next_24h",
        "place": "all",
        "severity": "warning",
        "enabled": True,
        **overrides,
    }
    return WeatherAlertRuleConfiguration.model_validate(values)


def _snapshot(**overrides: object) -> WeatherAlertRuleSnapshot:
    return WeatherAlertRuleSnapshot.model_validate(
        {
            **_frost().model_dump(mode="json"),
            "id": str(uuid4()),
            "updated_at": "2026-11-20T08:00:00+00:00",
            **overrides,
        }
    )


def _fmt(value: str | None) -> str:
    return value or ""


class TestConfirmationPolicy:
    @pytest.mark.parametrize(
        "intent",
        [
            {"weather_alerts_enabled": True},
            {"weather_alerts_official_level": "extreme"},
            {"weather_alerts_notify_start_hour": 8, "weather_alerts_notify_end_hour": 21},
        ],
    )
    def test_the_reversible_preferences_apply_directly(self, intent: dict[str, object]) -> None:
        assert requires_confirmation("weather_alert_preferences.update", intent) is False

    @pytest.mark.parametrize(
        "operation",
        ["weather_alert_rule.create", "weather_alert_rule.update", "weather_alert_rule.delete"],
    )
    def test_a_rule_always_asks(self, operation: str) -> None:
        assert requires_confirmation(operation, {"anything": True}) is True


class TestInputs:
    def test_a_change_names_at_least_one_field_and_never_a_null(self) -> None:
        with pytest.raises(ValidationError):
            WeatherAlertRuleChanges()
        with pytest.raises(ValidationError):
            WeatherAlertRuleChanges(threshold=None)
        with pytest.raises(ValidationError):
            WeatherAlertPreferencesPatch()
        with pytest.raises(ValidationError):
            WeatherAlertPreferencesPatch(weather_alerts_enabled=None)

    def test_an_hour_outside_the_day_or_a_threshold_outside_its_measure_is_refused(self) -> None:
        with pytest.raises(ValidationError):
            WeatherAlertPreferencesPatch(weather_alerts_notify_end_hour=24)
        with pytest.raises(ValidationError):
            _frost(metric="humidity", threshold=150.0)

    def test_nothing_beyond_the_contract_is_carried(self) -> None:
        with pytest.raises(ValidationError):
            _frost(user_id=str(uuid4()))

    def test_preferences_reach_the_service_under_its_own_field_names(self) -> None:
        patch = WeatherAlertPreferencesPatch(
            weather_alerts_enabled=True, weather_alerts_notify_start_hour=6
        )
        assert patch.service_changes() == {"enabled": True, "notify_start_hour": 6}


class TestCards:
    def test_a_creation_card_states_the_rule_in_words(self) -> None:
        patch = WeatherAlertRuleCreatePatch(
            weather_alert_rule_to_create=WeatherAlertRuleCreation(
                id=uuid4(), configuration=_frost()
            )
        )
        draft = build_action_content(
            uuid4(),
            WEATHER_ALERT_RULE_CREATE_OPERATION,
            patch,
            {"weather_alert_rule_to_create": None},
            patch.model_dump(mode="json", exclude_unset=True),
        )
        lines = render_application_preview(
            draft.model_dump(mode="json"), get_draft_preview_labels("fr"), _fmt
        )
        rows = [line.value for line in lines if isinstance(line, Row)]
        assert (
            "Gel matinal · Température ≤ 0°C · dans les 24 heures · tous mes lieux · avertissement"
            in rows
        )
        assert any(isinstance(line, Note) for line in lines)

    def test_an_update_card_shows_the_rule_before_and_after(self) -> None:
        before = _snapshot()
        after = WeatherAlertRuleSnapshot.model_validate(
            {**before.model_dump(mode="json"), "threshold": -3.0, "enabled": False}
        )
        patch = WeatherAlertRuleUpdatePatch(weather_alert_rule=after)
        draft = build_action_content(
            uuid4(),
            WEATHER_ALERT_RULE_UPDATE_OPERATION,
            patch,
            {"weather_alert_rule": before.model_dump(mode="json")},
            patch.model_dump(mode="json"),
        )
        lines = render_application_preview(
            draft.model_dump(mode="json"), get_draft_preview_labels("en"), _fmt
        )
        change = next(
            str(line.value) for line in lines if isinstance(line, Row) and line.label == "Rule"
        )
        assert "Temperature ≤ 0°C" in change and "Temperature ≤ -3°C" in change
        assert change.endswith("paused")

    def test_a_deletion_card_names_the_rule_and_says_its_history_stays(self) -> None:
        patch = WeatherAlertRuleDeletePatch(weather_alert_rule_to_delete=_snapshot())
        draft = build_action_content(
            uuid4(),
            WEATHER_ALERT_RULE_DELETE_OPERATION,
            patch,
            patch.model_dump(mode="json"),
            {"weather_alert_rule_to_delete": None},
        )
        labels = get_draft_preview_labels("de")
        lines = render_application_preview(draft.model_dump(mode="json"), labels, _fmt)
        assert Note(text=labels["application_weather_alert_rule_delete_note"]) in lines
        assert any(isinstance(line, Row) and "Gel matinal" in str(line.value) for line in lines)

    def test_a_card_whose_before_was_tampered_with_says_it_is_unavailable(self) -> None:
        patch = WeatherAlertRuleDeletePatch(weather_alert_rule_to_delete=_snapshot())
        draft = build_action_content(
            uuid4(),
            WEATHER_ALERT_RULE_DELETE_OPERATION,
            patch,
            {"weather_alert_rule_to_delete": _snapshot(name="Autre").model_dump(mode="json")},
            {"weather_alert_rule_to_delete": None},
        )
        labels = get_draft_preview_labels("fr")
        assert render_application_preview(draft.model_dump(mode="json"), labels, _fmt) == [
            Note(text=labels["application_unavailable"])
        ]

    @pytest.mark.parametrize("language", LANGUAGES)
    def test_every_rule_reads_in_every_language(self, language: Language) -> None:
        labels = get_draft_preview_labels(language)
        for metric in AlertMetric:
            for window in AlertWindow:
                for place in AlertPlace:
                    for severity in AlertSeverity:
                        line = rule_line(
                            _frost(
                                metric=metric.value,
                                threshold=METRIC_SPECS[metric].minimum,
                                window=window.value,
                                place=place.value,
                                severity=severity.value,
                                enabled=False,
                            ),
                            labels,
                        )
                        assert line.startswith("Gel matinal · ") and line.count(" · ") == 5
