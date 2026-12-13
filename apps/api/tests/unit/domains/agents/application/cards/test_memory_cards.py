"""The cards of the memory operations, read as a person reads them.

Each case takes a real draft of the recorded corpus (built through the
production preparation), sets the values it speaks of, and reads the card the
chat draws.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from src.core.i18n import Language
from src.core.i18n_application_cards import APPLICATION_CARD_TITLES
from src.domains.agents.display.icons import Icons
from tests.unit.domains.agents.application.cards.drafts import recorded, reshaped, with_values
from tests.unit.domains.agents.application.cards.reading import (
    CHANGED,
    LANGUAGES,
    REMOVED,
    card,
    facts,
    head,
    html,
    speaks_its_language,
    unavailable,
    warned,
)

pytestmark = pytest.mark.unit

BRAIN = "\N{BRAIN}"
OPERATIONS = (
    "memories.create",
    "memories.update",
    "memories.delete",
    "memories.delete_all",
    "memories.pin",
    "memories.export",
    "memories.import",
)
TEA = {
    "content": "Je préfère le thé au café",
    "category": "preference",
    "trigger_topic": "boissons",
    "usage_nuance": "Surtout le matin",
    "importance": 0.0,
    "emotional_weight": 0,
}


def _creation(**fields: object) -> dict[str, object]:
    return with_values(
        recorded("memories.create"),
        "memory_to_create.configuration",
        {**TEA, **fields},
        sides=("after", "intent"),
    )


def _update(**changes: object) -> dict[str, object]:
    """A stored memory (:data:`TEA`) and what the person asks of it."""
    everywhere = ("before", "after", "intent")
    stored = with_values(
        recorded("memories.update"), "memory_configuration.configuration", TEA, sides=everywhere
    )
    asked = with_values(stored, "memory_configuration", {"changes": changes}, sides=everywhere)
    return with_values(
        asked, "memory_configuration.configuration", changes, sides=("after", "intent")
    )


def _removal(*, pinned: bool) -> dict[str, object]:
    return with_values(
        recorded("memories.delete"),
        "memory_to_delete",
        {"content": TEA["content"], "category": "preference", "pinned": pinned},
        sides=("before", "intent"),
    )


def _erasure(**counts: object) -> dict[str, object]:
    return with_values(
        recorded("memories.delete_all"), "memories_to_delete", counts, sides=("before", "intent")
    )


def _pin(*, pinned: bool) -> dict[str, object]:
    """A stored memory whose pin is set to ``pinned`` from the opposite state."""
    content = with_values(
        recorded("memories.pin"),
        "memory_pin.expected",
        {"content": TEA["content"], "pinned": not pinned},
        sides=("before", "after", "intent"),
    )
    return reshaped(
        content,
        {
            "before.memory_pin.pinned": not pinned,
            "after.memory_pin.pinned": pinned,
            "intent.memory_pin.pinned": pinned,
        },
    )


class TestCreation:
    def test_a_new_memory_says_what_is_remembered_and_how_it_is_filed(self) -> None:
        spec = card(_creation())
        assert head(spec) == ("Ajouter un souvenir", BRAIN, Icons.SKILLS)
        assert facts(spec) == [
            ("Souvenir", "Je préfère le thé au café"),
            ("Catégorie", "Préférences"),
            ("Sujet déclencheur", "boissons"),
            ("Nuance d’usage", "Surtout le matin"),
        ]
        assert warned(spec) == []

    def test_a_weight_or_an_importance_is_said_only_when_it_is_set(self) -> None:
        spec = card(_creation(importance=0.8, emotional_weight=-3))
        assert facts(spec)[-2:] == [("Importance", "0.8"), ("Poids émotionnel", "-3")]

    def test_what_nobody_filled_is_no_row(self) -> None:
        spec = card(_creation(trigger_topic="", usage_nuance=""))
        assert facts(spec) == [
            ("Souvenir", "Je préfère le thé au café"),
            ("Catégorie", "Préférences"),
        ]

    @pytest.mark.parametrize(
        "tamper",
        [
            {"command_id": str(uuid4())},
            {"before": {"memory_to_create": {"content": "already there"}}},
        ],
    )
    def test_a_creation_whose_sides_disagree_is_unavailable(
        self, tamper: dict[str, object]
    ) -> None:
        assert unavailable(card({**_creation(), **tamper}))

    def test_what_is_remembered_is_data_never_markup(self) -> None:
        drawn = html(card(_creation(content="<script>alert(1)</script>")))
        assert "<script>" not in drawn and "&lt;script&gt;" in drawn


class TestUpdate:
    def test_a_change_names_the_memory_and_reads_old_then_new(self) -> None:
        spec = card(_update(importance=0.8, category="personal"))
        assert head(spec) == ("Modifier un souvenir", f"{CHANGED}{BRAIN}", Icons.EDIT)
        assert facts(spec) == [
            ("Souvenir", "Je préfère le thé au café"),
            ("Catégorie", "Préférences → Personnel"),
            ("Importance", "0 → 0.8"),
        ]
        assert warned(spec) == []

    def test_a_new_wording_reads_old_then_new(self) -> None:
        spec = card(_update(content="Je préfère le café"))
        assert facts(spec) == [("Souvenir", "Je préfère le thé au café → Je préfère le café")]

    def test_a_cleared_field_says_nothing_is_left(self) -> None:
        spec = card(_update(trigger_topic="", emotional_weight=4))
        assert facts(spec)[1:] == [
            ("Sujet déclencheur", "boissons → rien"),
            ("Poids émotionnel", "0 → 4"),
        ]


class TestRemoval:
    def test_a_removal_names_the_memory_that_goes(self) -> None:
        spec = card(_removal(pinned=False))
        assert head(spec) == ("Supprimer un souvenir", f"{REMOVED}{BRAIN}", Icons.DELETE)
        assert facts(spec) == [
            ("Souvenir", "Je préfère le thé au café"),
            ("Catégorie", "Préférences"),
        ]
        assert warned(spec) == []

    def test_a_pinned_memory_says_it_goes_all_the_same(self) -> None:
        assert warned(card(_removal(pinned=True))) == [
            "Ce souvenir est épinglé : il est supprimé quand même."
        ]


class TestErasure:
    def test_an_erasure_counts_what_goes_and_what_is_kept(self) -> None:
        spec = card(
            _erasure(
                selected_count=42,
                by_category={"personal": 40, "procedural": 2},
                preserve_pinned=True,
                preserved_count=10,
                pinned_count=0,
            )
        )
        assert head(spec) == ("Supprimer tous les souvenirs", f"{REMOVED}{BRAIN}", Icons.DELETE)
        assert facts(spec) == [
            ("Souvenirs", "42"),
            ("Par catégorie", "Personnel (40), Règles et directives (2)"),
            ("Épinglés conservés", "10"),
        ]
        assert warned(spec) == ["Cette suppression est définitive."]

    def test_an_erasure_that_spares_nothing_counts_the_pinned_ones_that_go(self) -> None:
        spec = card(
            _erasure(
                selected_count=52,
                by_category={"personal": 50, "procedural": 2},
                preserve_pinned=False,
                preserved_count=0,
                pinned_count=10,
            )
        )
        assert facts(spec) == [
            ("Souvenirs", "52"),
            ("Par catégorie", "Personnel (50), Règles et directives (2)"),
            ("Dont épinglés", "10"),
        ]


class TestPin:
    def test_pinning_names_the_memory_and_what_the_pin_protects_it_from(self) -> None:
        spec = card(_pin(pinned=True))
        assert head(spec) == (
            "Épingler ou désépingler un souvenir",
            f"{CHANGED}{BRAIN}",
            Icons.EDIT,
        )
        assert facts(spec) == [
            ("Souvenir", "Je préfère le thé au café"),
            ("Épinglage", "Non épinglé → Épinglé"),
        ]
        assert warned(spec) == ["Épinglé, ce souvenir est protégé de l’oubli automatique."]

    def test_unpinning_says_the_memory_may_fade(self) -> None:
        spec = card(_pin(pinned=False))
        assert facts(spec)[-1] == ("Épinglage", "Épinglé → Non épinglé")
        assert warned(spec) == ["Désépinglé, ce souvenir pourra s’effacer avec le temps."]

    def test_a_pin_whose_snapshot_disagrees_with_its_state_is_unavailable(self) -> None:
        content = reshaped(_pin(pinned=True), {"before.memory_pin.pinned": True})
        assert unavailable(card(content))


class TestExport:
    def test_an_export_says_how_much_leaves_and_in_which_format(self) -> None:
        content = with_values(
            recorded("memories.export"),
            "management_export",
            {"selected_count": 603, "format": "json"},
            sides=("after", "intent"),
        )
        spec = card(content)
        assert head(spec) == ("Exporter tes souvenirs", BRAIN, Icons.SKILLS)
        assert facts(spec) == [("Souvenirs", "603"), ("Format", "JSON")]
        assert warned(spec) == ["Le téléchargement démarre dans ton navigateur après confirmation."]

    def test_an_export_of_something_already_there_is_unavailable(self) -> None:
        content = {
            **recorded("memories.export"),
            "before": {"management_export": {"format": "csv"}},
        }
        assert unavailable(card(content))


class TestImport:
    def test_an_import_counts_what_the_file_brings(self) -> None:
        counts = {"new": 9, "already_present": 2, "duplicates": 1, "invalid": 0, "total": 12}
        content = with_values(
            recorded("memories.import"),
            "memories_import",
            {"file_name": "souvenirs.csv", **counts},
            sides=("before", "intent"),
        )
        content = reshaped(content, {"after.memories_import.memories_to_create": 9})
        spec = card(content)
        assert head(spec) == ("Importer des souvenirs", BRAIN, Icons.SKILLS)
        assert facts(spec) == [
            ("Fichier", "souvenirs.csv"),
            ("Nouveaux souvenirs", "9"),
            ("Déjà présents", "2"),
            ("Doublons du fichier", "1"),
        ]
        # A vector per memory it creates: a cost that grows with the file.
        assert warned(spec) == ["Le calcul de leurs vecteurs compte dans ton usage."]

    def test_a_file_that_brings_nothing_new_costs_nothing(self) -> None:
        counts = {"new": 0, "already_present": 12, "duplicates": 0, "invalid": 0, "total": 12}
        content = with_values(
            recorded("memories.import"), "memories_import", counts, sides=("before", "intent")
        )
        content = reshaped(content, {"after.memories_import.memories_to_create": 0})
        spec = card(content)
        assert ("Nouveaux souvenirs", "0") in facts(spec) and warned(spec) == []


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("operation", OPERATIONS)
def test_every_language_draws_the_card_in_its_own_words(language: Language, operation: str) -> None:
    spec = card(recorded(operation), language)
    assert spec.title == APPLICATION_CARD_TITLES[language][operation]
    assert len(spec.lines) >= 2 and speaks_its_language(spec)
