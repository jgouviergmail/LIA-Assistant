"""The cards of the journal operations, read as a person reads them.

Each case takes a real draft of the recorded corpus, sets the values it speaks
of, and reads the card the chat draws.
"""

from __future__ import annotations

import pytest

from src.core.i18n import Language
from src.core.i18n_application_cards import APPLICATION_CARD_TITLES
from src.domains.agents.application.setting_choices import setting_choices
from src.domains.agents.display.icons import Icons
from tests.unit.domains.agents.application.cards.drafts import (
    SOMETHING,
    recorded,
    settings_patch,
    with_values,
)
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

NOTEBOOK = "\N{NOTEBOOK WITH DECORATIVE COVER}"
GEAR = "\N{GEAR}\N{VARIATION SELECTOR-16}"
OPERATIONS = (
    "journal_entries.create",
    "journal_entries.update",
    "journal_entries.delete",
    "journal_portrait.feedback",
    "journals.consolidate",
    "journals.export",
)
REWRITES = "LIA peut créer, fusionner, modifier ou supprimer des entrées."
COUNTS = "Cette action appelle un modèle et compte dans ton usage."
ENTRY = {
    "title": "Réunion d’équipe",
    "content": "Le ton direct passe mieux.",
    "mood": "reflective",
    "search_hints": ["réunion", "ton"],
    "confidence": "medium",
    "level": "L1",
}


def _update(kept: dict[str, object] | None = None, **asked: object) -> dict[str, object]:
    """A stored entry (:data:`ENTRY`), what the person asks of it and what the service projects.

    Args:
        kept: What the service keeps although the person asked otherwise (a
            confidence the entry's evidence caps).
        asked: The changes the person asks.
    """
    projected = {**ENTRY, **asked, **(kept or {})}
    content = with_values(
        recorded("journal_entries.update"), "journal_entry", ENTRY, sides=("before",)
    )
    content = with_values(content, "journal_configuration.expected.entry", ENTRY, sides=("intent",))
    content = with_values(content, "journal_configuration", {"changes": asked}, sides=("intent",))
    content = with_values(content, "journal_entry", projected, sides=("after",))
    return with_values(content, "journal_configuration.projected", projected, sides=("intent",))


def _feedback(comment: str, highlighted: str | None = None) -> dict[str, object]:
    """A correction of the portrait, stored as the application composes it."""
    stored = comment
    if highlighted is not None:
        stored = f"User highlighted: «{highlighted}»\nUser feedback: {comment}"
    content = with_values(
        recorded("journal_portrait.feedback"),
        "journal_feedback.request",
        {"comment": comment, "highlighted_section": highlighted},
        sides=("intent",),
    )
    return with_values(
        content, "journal_feedback.correction", {"content": stored}, sides=("before", "after")
    )


class TestCreation:
    def test_a_new_entry_says_its_title_its_text_and_how_it_is_filed(self) -> None:
        content = with_values(
            recorded("journal_entries.create"),
            "journal_entry_to_create.configuration",
            {
                "title": "Réunion d’équipe",
                "content": "Le ton direct passe mieux.\nÀ garder pour les prochaines.",
                "theme": "learnings",
                "mood": "satisfied",
                "search_hints": ["réunion", "ton"],
            },
            sides=("after", "intent"),
        )
        spec = card(content)
        assert head(spec) == ("Créer une entrée de journal", NOTEBOOK, Icons.BOOK)
        assert facts(spec) == [
            ("Titre", "Réunion d’équipe"),
            ("Contenu", "Le ton direct passe mieux.\nÀ garder pour les prochaines."),
            ("Thème", "Apprentissages"),
            ("Humeur", "Satisfait"),
            ("Mots-clés", "réunion, ton"),
        ]
        assert warned(spec) == []


class TestUpdate:
    def test_a_new_text_names_the_entry_and_reads_old_then_new(self) -> None:
        spec = card(_update(content="Le ton direct passe bien."))
        assert head(spec) == ("Modifier une entrée de journal", f"{CHANGED}{NOTEBOOK}", Icons.EDIT)
        assert facts(spec) == [
            ("Titre", "Réunion d’équipe"),
            ("Contenu", "Le ton direct passe mieux. → Le ton direct passe bien."),
        ]

    def test_what_the_person_did_not_change_stays_unsaid(self) -> None:
        spec = card(_update(mood="curious", confidence="low", search_hints=[]))
        assert facts(spec) == [
            ("Titre", "Réunion d’équipe"),
            ("Humeur", "Réflexif → Curieux"),
            ("Mots-clés", "réunion, ton → rien"),
            ("Confiance", "observée → hypothèse"),
        ]

    def test_a_confidence_the_service_caps_is_said_as_it_will_stand(self) -> None:
        """Asked « high », kept « medium »: the card says the effective value, not the asked one."""
        spec = card(_update({"confidence": "medium"}, confidence="high"))
        assert facts(spec) == [("Titre", "Réunion d’équipe"), ("Confiance", "observée")]

    @pytest.mark.parametrize("language", LANGUAGES)
    def test_a_confidence_reads_as_the_journals_screen_names_it(self, language: Language) -> None:
        """The entry's epistemic status in its screen's words (ADR-410), never a copy of them."""
        named = setting_choices()["journals.confidence"][language]
        for confidence in ("low", "high"):
            spec = card(_update(confidence=confidence), language)
            assert facts(spec)[-1][1] == f"{named['medium']} → {named[confidence]}"

    def test_the_counters_the_service_renews_are_not_the_persons_change(self) -> None:
        content = _update(content="Le ton direct passe bien.")
        renewed = {"revision": 4, "char_count": 25, "evidence_count": 0, "contradiction_count": 0}
        content = with_values(content, "journal_entry", renewed, sides=("after",))
        content = with_values(
            content, "journal_configuration.projected", renewed, sides=("intent",)
        )
        assert [label for label, _words in facts(card(content))] == ["Titre", "Contenu"]


class TestRemoval:
    def test_removing_one_entry_names_it(self) -> None:
        one = recorded(
            "journal_entries.delete", {"before.journal_entries_to_delete.entry": SOMETHING}
        )
        content = with_values(
            one,
            "journal_entries_to_delete.entry",
            {"title": "Réunion d’équipe", "theme": "learnings"},
            sides=("before", "intent"),
        )
        spec = card(content)
        assert head(spec) == (
            "Supprimer des entrées de journal",
            f"{REMOVED}{NOTEBOOK}",
            Icons.DELETE,
        )
        assert facts(spec) == [("Titre", "Réunion d’équipe"), ("Thème", "Apprentissages")]
        assert warned(spec) == []

    def test_removing_every_entry_counts_them_and_says_it_is_final(self) -> None:
        everything = recorded(
            "journal_entries.delete", {"before.journal_entries_to_delete.entry": None}
        )
        content = with_values(
            everything, "journal_entries_to_delete", {"entries": 203}, sides=("before", "intent")
        )
        spec = card(content)
        assert facts(spec) == [("Entrées", "203")]
        assert warned(spec) == ["Cette suppression est définitive."]


class TestPortraitFeedback:
    def test_a_correction_reads_the_persons_own_words(self) -> None:
        spec = card(_feedback("Je ne suis plus étudiant."))
        assert head(spec) == ("Donner un avis sur le portrait", NOTEBOOK, Icons.BOOK)
        assert facts(spec)[0] == ("Correction", "Je ne suis plus étudiant.")
        assert warned(spec) == [REWRITES, COUNTS]

    def test_the_passage_it_corrects_is_shown_apart_never_as_scaffolding(self) -> None:
        spec = card(_feedback("Je ne suis plus étudiant.", "étudiant en droit"))
        assert facts(spec)[:2] == [
            ("Passage du portrait", "étudiant en droit"),
            ("Correction", "Je ne suis plus étudiant."),
        ]
        assert "User highlighted" not in str(spec.lines)


class TestConsolidation:
    def test_a_consolidation_says_what_it_works_on_and_what_it_may_do(self) -> None:
        content = with_values(
            recorded("journals.consolidate"),
            "journal_consolidation",
            {"owned_entries": 12},
            sides=("before", "after"),
        )
        content = with_values(
            content, "journal_consolidation.corpus", {"entries": 12}, sides=("intent",)
        )
        spec = card(content)
        assert head(spec) == ("Consolider les journaux", NOTEBOOK, Icons.BOOK)
        assert facts(spec)[0] == ("Entrées", "12")
        assert facts(spec)[1][0] == "Lire l’historique des échanges"
        assert warned(spec) == [REWRITES, COUNTS]


class TestSettings:
    def test_a_patch_reads_each_setting_old_then_new(self) -> None:
        spec = card(
            settings_patch(
                "journal_settings.update",
                {"journal_context_max_results": 5, "journal_consolidation_enabled": True},
                {"journal_context_max_results": 3, "journal_consolidation_enabled": False},
            )
        )
        assert head(spec) == ("Modifier les réglages des journaux", GEAR, Icons.SETTINGS)
        assert facts(spec) == [
            ("Entrées du contexte", "5 → 3"),
            ("Consolidation en arrière-plan", "Oui → Non"),
        ]
        assert warned(spec) == []

    def test_a_portrait_setting_asked_as_it_stands_rebuilds_nothing(self) -> None:
        """The service invalidates the portrait on a CHANGE alone (``preference_commands``)."""
        same = settings_patch(
            "journal_settings.update", {"journals_enabled": True}, {"journals_enabled": True}
        )
        assert warned(card(same)) == []

    @pytest.mark.parametrize(
        ("setting", "before", "after"),
        [
            ("journals_enabled", True, False),
            ("journal_consolidation_with_history", False, True),
            ("journal_max_total_chars", 10000, 5000),
            ("journal_max_entry_chars", 300, 200),
        ],
    )
    def test_a_setting_the_portrait_rests_on_says_it_will_be_rebuilt(
        self, setting: str, before: object, after: object
    ) -> None:
        spec = card(settings_patch("journal_settings.update", {setting: before}, {setting: after}))
        assert warned(spec) == ["Le portrait devra être recalculé."]


class TestExport:
    def test_an_export_says_how_much_leaves_and_in_which_format(self) -> None:
        content = with_values(
            recorded("journals.export"),
            "management_export",
            {"selected_count": 2, "format": "json"},
            sides=("after", "intent"),
        )
        spec = card(content)
        assert head(spec) == ("Exporter tes journaux", NOTEBOOK, Icons.BOOK)
        assert facts(spec) == [("Entrées", "2"), ("Format", "JSON")]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("operation", OPERATIONS)
def test_every_language_draws_the_card_in_its_own_words(language: Language, operation: str) -> None:
    spec = card(recorded(operation), language)
    assert spec.title == APPLICATION_CARD_TITLES[language][operation]
    assert len(spec.lines) >= 2 and speaks_its_language(spec)
