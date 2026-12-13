"""The cards of the weather alert rule operations, read as a person reads them.

A rule is a name, a condition (« Température ≤ 0°C »), when and where it is
checked and how loud it warns. Each case takes a real draft of the recorded
corpus and sets the values it speaks of.
"""

from __future__ import annotations

import pytest

from src.core.i18n import Language
from src.core.i18n_application_cards import APPLICATION_CARD_TITLES
from src.domains.agents.display.icons import Icons
from tests.unit.domains.agents.application.cards.drafts import recorded, with_values
from tests.unit.domains.agents.application.cards.reading import (
    CHANGED,
    LANGUAGES,
    REMOVED,
    card,
    facts,
    head,
    speaks_its_language,
    warned,
)

pytestmark = pytest.mark.unit

STORM = "\N{THUNDER CLOUD AND RAIN}\N{VARIATION SELECTOR-16}"
OPERATIONS = ("weather_alert_rule.create", "weather_alert_rule.update", "weather_alert_rule.delete")
FROST = {
    "name": "Gel matinal",
    "metric": "temperature",
    "operator": "lte",
    "threshold": 0.0,
    "window": "next_24h",
    "place": "all",
    "severity": "warning",
    "enabled": True,
}
CRITICAL = "Une alerte critique te parvient même en dehors de tes heures de notification."
FROST_ROWS = [
    ("Nom", "Gel matinal"),
    ("Condition", "Température ≤ 0°C"),
    ("Quand", "Dans les 24 heures"),
    ("Où", "Tous mes lieux"),
    ("Niveau d’alerte", "Avertissement"),
]


def _creation(**fields: object) -> dict[str, object]:
    return with_values(
        recorded("weather_alert_rule.create"),
        "weather_alert_rule_to_create.configuration",
        {**FROST, **fields},
        sides=("after", "intent"),
    )


def _update(**changes: object) -> dict[str, object]:
    """A stored rule (:data:`FROST`) as it will read once changed."""
    stored = with_values(
        recorded("weather_alert_rule.update"),
        "weather_alert_rule",
        FROST,
        sides=("before", "after", "intent"),
    )
    return with_values(stored, "weather_alert_rule", changes, sides=("after", "intent"))


class TestCreation:
    def test_a_new_rule_reads_as_a_sentence_never_as_fields(self) -> None:
        spec = card(_creation())
        assert head(spec) == ("Créer une règle d’alerte météo", STORM, Icons.STORMY)
        assert facts(spec) == FROST_ROWS
        assert warned(spec) == []

    def test_a_rule_created_paused_says_it_will_stay_silent(self) -> None:
        assert warned(card(_creation(enabled=False))) == [
            "Créée en pause : elle ne t’alertera qu’une fois activée."
        ]

    def test_a_critical_rule_says_it_reaches_you_outside_your_hours(self) -> None:
        assert warned(card(_creation(severity="critical"))) == [CRITICAL]

    def test_another_measure_reads_with_its_own_unit_and_comparison(self) -> None:
        spec = card(_creation(metric="wind_gust", operator="gte", threshold=70.0, window="now"))
        assert facts(spec)[1:3] == [("Condition", "Rafales ≥ 70 km/h"), ("Quand", "Maintenant")]


class TestUpdate:
    def test_a_change_names_the_rule_and_reads_old_then_new(self) -> None:
        spec = card(_update(threshold=-3.0, enabled=False))
        assert head(spec) == ("Modifier une règle d’alerte météo", f"{CHANGED}{STORM}", Icons.EDIT)
        assert facts(spec) == [
            ("Nom", "Gel matinal"),
            ("Condition", "Température ≤ 0°C → Température ≤ -3°C"),
            ("État", "Active → En pause"),
        ]
        assert warned(spec) == []

    def test_what_does_not_change_is_not_repeated(self) -> None:
        spec = card(_update(severity="critical"))
        assert facts(spec) == [
            ("Nom", "Gel matinal"),
            ("Niveau d’alerte", "Avertissement → Critique"),
        ]
        assert warned(spec) == [CRITICAL]

    def test_a_rule_that_stays_critical_is_not_warned_of_again(self) -> None:
        critical = with_values(
            recorded("weather_alert_rule.update"),
            "weather_alert_rule",
            {**FROST, "severity": "critical"},
            sides=("before", "after", "intent"),
        )
        moved = with_values(
            critical, "weather_alert_rule", {"threshold": -3.0}, sides=("after", "intent")
        )
        assert warned(card(moved)) == []


class TestRemoval:
    def test_a_removal_reads_the_rule_and_says_its_history_stays(self) -> None:
        content = with_values(
            recorded("weather_alert_rule.delete"),
            "weather_alert_rule_to_delete",
            FROST,
            sides=("before", "intent"),
        )
        spec = card(content)
        assert head(spec) == (
            "Supprimer une règle d’alerte météo",
            f"{REMOVED}{STORM}",
            Icons.DELETE,
        )
        assert facts(spec) == FROST_ROWS
        assert warned(spec) == ["Ses alertes passées restent dans l’historique."]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("operation", OPERATIONS)
def test_every_language_draws_the_card_in_its_own_words(language: Language, operation: str) -> None:
    spec = card(recorded(operation), language)
    assert spec.title == APPLICATION_CARD_TITLES[language][operation]
    assert len(spec.lines) >= 2 and speaks_its_language(spec)
