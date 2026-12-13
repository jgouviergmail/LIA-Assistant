"""The cards of the Relations operations: context, debriefs, favourites, groupings, settings.

Each case takes a real draft of the recorded corpus (built through the
production preparation) and reads the card the chat draws.
"""

from __future__ import annotations

import pytest

from src.core.i18n import Language
from src.core.i18n_application_cards import APPLICATION_CARD_TITLES
from src.domains.agents.display.icons import Icons
from tests.unit.domains.agents.application.cards.drafts import recorded
from tests.unit.domains.agents.application.cards.reading import (
    CHANGED,
    LANGUAGES,
    card,
    facts,
    head,
    speaks_its_language,
    warned,
)

pytestmark = pytest.mark.unit

PEOPLE = "\N{BUSTS IN SILHOUETTE}"
OPERATIONS = (
    "relation_context.refresh",
    "relation_debrief.build",
    "relation_favorite.update",
    "relation_grouping.update",
    "relation_settings.update",
)
WRITING_COUNTS = "La rédaction compte dans ton usage."
EXCHANGES = ("Sens des échanges", "Reçu, Envoyé")
ROLES = ("Rôle dans les rendez-vous", "Participant, Organisateur")
MAX_ITEMS = ("Éléments max par section", "5")


class TestReading:
    def test_a_refresh_names_whom_and_which_sources(self) -> None:
        spec = card(recorded("relation_context.refresh"))
        assert head(spec) == ("Actualiser le contexte d’une relation", PEOPLE, Icons.GROUP)
        assert facts(spec) == [("Personne", "Alice"), ("Sections", "Emails")]
        assert warned(spec) == [
            "Ces sources sont relues sans leur cache ; leurs quotas s’appliquent."
        ]

    def test_a_debrief_says_what_it_reads_in_the_screen_s_words(self) -> None:
        spec = card(
            recorded("relation_debrief.build", {"before.relation_debrief.status": "absent"})
        )
        assert facts(spec) == [
            ("Personne", "Alice"),
            (
                "Sections",
                "Engagements, Appels récents, Souvenirs, Messages, Fiche contact, Emails, "
                "Rendez-vous",
            ),
            EXCHANGES,
            ROLES,
            MAX_ITEMS,
        ]
        assert warned(spec) == [WRITING_COUNTS]

    def test_a_forced_debrief_is_written_again(self) -> None:
        spec = card(recorded("relation_debrief.build", {"before.relation_debrief.force": True}))
        assert warned(spec) == ["Il est réécrit même si rien n’a changé.", WRITING_COUNTS]


class TestFavouritesAndGroups:
    def test_unstarring_says_the_grouped_names_follow(self) -> None:
        spec = card(
            recorded("relation_favorite.update", {"after.relation_favorite.starred": False})
        )
        assert head(spec)[1:] == (f"{CHANGED}{PEOPLE}", Icons.EDIT)
        assert facts(spec) == [("Personne", "Alice"), ("Favori", "Oui → Non")]
        assert warned(spec) == ["Les noms regroupés sous cette fiche perdent aussi le favori."]

    def test_starring_warns_of_nothing(self) -> None:
        spec = card(recorded("relation_favorite.update", {"after.relation_favorite.starred": True}))
        assert facts(spec) == [("Personne", "Bob"), ("Favori", "Non → Oui")]
        assert warned(spec) == []

    def test_a_merge_names_both_cards(self) -> None:
        spec = card(
            recorded("relation_grouping.update", {"before.relation_grouping.target": "Bob"})
        )
        assert facts(spec) == [
            ("Action", "Fusionner"),
            ("Fiche", "Papa"),
            ("Fusionnée avec", "Bob"),
        ]
        assert warned(spec) == []

    def test_a_split_says_the_saved_debriefs_go(self) -> None:
        spec = card(
            recorded("relation_grouping.update", {"before.relation_grouping.stored_debriefs": 2})
        )
        assert facts(spec) == [("Action", "Séparer"), ("Fiche", "Papa")]
        assert warned(spec) == ["Les débriefs enregistrés de ces fiches sont supprimés."]


class TestSettings:
    def test_a_scope_with_no_section_says_the_point_has_nothing_to_read(self) -> None:
        spec = card(recorded("relation_settings.update", {"after.relation_debrief_enabled": False}))
        # A scope nobody set reads as the defaults, never as « nothing ».
        assert facts(spec) == [
            ("Débrief quotidien", "Oui → Non"),
            ("Sections", "Par défaut → rien"),
            ("Sens des échanges", "Par défaut → Reçu, Envoyé"),
            ("Rôle dans les rendez-vous", "Par défaut → Participant, Organisateur"),
            ("Éléments max par section", "Par défaut → 5"),
        ]
        assert warned(spec) == [
            "Aucune section sélectionnée : le point 360° n'aurait rien à consulter."
        ]

    def test_a_switch_named_and_unchanged_is_said_as_it_stands(self) -> None:
        spec = card(recorded("relation_settings.update", {"after.relation_debrief_enabled": True}))
        assert facts(spec) == [("Débrief quotidien", "Oui")]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("operation", OPERATIONS)
def test_every_language_draws_the_card_in_its_own_words(language: Language, operation: str) -> None:
    spec = card(recorded(operation), language)
    assert spec.title == APPLICATION_CARD_TITLES[language][operation]
    assert len(spec.lines) >= 2 and speaks_its_language(spec)
