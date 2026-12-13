"""The cards of the proactive discussions' operations: their settings and their context.

Each case takes a real draft — recorded through the production preparation, or
built through its schemas when no test records one — and reads the card the
chat draws.
"""

from __future__ import annotations

import pytest

from src.core.i18n import Language
from src.core.i18n_application_cards import APPLICATION_CARD_TITLES
from src.domains.agents.display.icons import Icons
from tests.unit.domains.agents.application.cards.corpus_work import (
    context_item_use,
    context_purge_of,
    context_rebuild_of,
    discussion_settings,
    discussion_sources,
)
from tests.unit.domains.agents.application.cards.drafts import recorded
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

THOUGHT = "\N{THOUGHT BALLOON}"
OPERATIONS = (
    "discussion_context.purge",
    "discussion_context.rebuild",
    "discussion_context.use",
    "proactive_discussions.update",
)


def _real(operation: str) -> dict[str, object]:
    """A real draft of the operation: no test records a context item's use."""
    return context_item_use(False) if operation == "discussion_context.use" else recorded(operation)


class TestSettings:
    def test_allowing_discussions_without_a_daily_limit(self) -> None:
        spec = card(recorded("proactive_discussions.update"))
        assert head(spec) == (
            "Modifier les réglages des discussions proactives",
            f"{CHANGED}{THOUGHT}",
            Icons.EDIT,
        )
        assert facts(spec) == [
            ("Autoriser LIA à engager une discussion", "Non → Oui"),
            ("Maximum par jour", "2 → Sans limite"),
        ]

    def test_the_window_reads_as_times_of_day_never_as_durations(self) -> None:
        spec = card(discussion_settings({"start_hour": 8, "end_hour": 21}))
        assert facts(spec) == [
            ("Début du créneau", "09:00 → 08:00"),
            ("Fin du créneau", "20:00 → 21:00"),
        ]

    def test_sources_and_topics_read_in_the_screen_s_words(self) -> None:
        spec = card(discussion_sources(("calendar", "memories"), ("health",)))
        assert facts(spec) == [
            ("Données autorisées", "rien → Rendez-vous, Mémoires"),
            (
                "Sujets sensibles autorisés",
                "Santé, Relations personnelles, Finances, Deuil, Intimité → Santé",
            ),
        ]


class TestContext:
    def test_purging_an_empty_context_says_there_is_nothing(self) -> None:
        spec = card(recorded("discussion_context.purge"))
        assert head(spec) == (
            "Purger le contexte des discussions proactives",
            f"{REMOVED}{THOUGHT}",
            Icons.DELETE,
        )
        # A count of nothing is no fact: the sentence says it.
        assert facts(spec) == []
        assert warned(spec) == ["Rien à purger : le contexte est vide."]

    def test_purging_chosen_items_names_them_and_counts_what_depends_on_them(self) -> None:
        spec = card(context_purge_of("Court le dimanche matin.", "Aime le jazz."))
        assert facts(spec) == [
            ("Éléments à purger", "Court le dimanche matin.\nAime le jazz."),
            ("Éléments concernés, dépendances comprises", "3"),
        ]
        assert warned(spec) == ["Cette suppression est définitive."]

    def test_a_rebuild_says_it_reads_the_sources_again_and_counts(self) -> None:
        spec = card(context_rebuild_of(12))
        assert head(spec)[2] == Icons.FORUM
        assert facts(spec) == [("Éléments du contexte", "12")]
        assert warned(spec) == [
            "La reconstruction relit tes sources autorisées et compte dans ton usage."
        ]

    @pytest.mark.parametrize(
        ("usable", "change"),
        [
            (False, "Utilisable pour les discussions → Non utilisable"),
            (True, "Non utilisable → Utilisable pour les discussions"),
        ],
        ids=["set aside", "allowed again"],
    )
    def test_an_item_is_named_and_its_use_changes(self, usable: bool, change: str) -> None:
        spec = card(context_item_use(usable))
        assert facts(spec) == [
            ("Élément", "Prépare un semi-marathon en avril."),
            ("Utilisation", change),
        ]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("operation", OPERATIONS)
def test_every_language_draws_the_card_in_its_own_words(language: Language, operation: str) -> None:
    spec = card(_real(operation), language)
    assert spec.title == APPLICATION_CARD_TITLES[language][operation]
    assert len(spec.lines) >= 2 and speaks_its_language(spec)
