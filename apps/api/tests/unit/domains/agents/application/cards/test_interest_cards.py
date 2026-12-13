"""The cards of the interest operations, read as a person reads them.

Each case takes a real draft of the recorded corpus, sets the values it speaks
of, and reads the card the chat draws.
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
    speaks_its_language,
    unavailable,
    warned,
)

pytestmark = pytest.mark.unit

BULB = "\N{ELECTRIC LIGHT BULB}"
OPERATIONS = (
    "interests.create",
    "interests.update",
    "interests.delete",
    "interests.delete_all",
    "interests.feedback",
    "interests.reactivate",
    "interests.export",
)
STARS = {"topic": "Astronomie", "category": "science", "positive_signals": 3, "negative_signals": 1}


def _update(**changes: object) -> dict[str, object]:
    """A stored interest (:data:`STARS`) and what the person asks of it."""
    everywhere = ("before", "after", "intent")
    stored = with_values(
        recorded("interests.update"),
        "interest_configuration.configuration",
        STARS,
        sides=everywhere,
    )
    asked = with_values(stored, "interest_configuration", {"changes": changes}, sides=everywhere)
    return with_values(
        asked, "interest_configuration.configuration", changes, sides=("after", "intent")
    )


def _removal(status: str) -> dict[str, object]:
    content = with_values(
        recorded("interests.delete"),
        "interest_to_delete.configuration",
        STARS,
        sides=("before", "intent"),
    )
    return with_values(
        content, "interest_to_delete.expected", {"status": status}, sides=("before", "intent")
    )


def _erasure(*, blocked: int) -> dict[str, object]:
    return with_values(
        recorded("interests.delete_all"),
        "interests_to_delete",
        {
            "selected_count": 4 + blocked,
            "by_category": {"science": 4, "technology": blocked, "culture": 0},
            "by_status": {"active": 3, "blocked": blocked, "dormant": 1},
        },
        sides=("before", "intent"),
    )


def _feedback(kind: str, **after: object) -> dict[str, object]:
    """A feedback on a stored interest (:data:`STARS`), and what it moves."""
    content = with_values(
        recorded("interests.feedback", {"before.interest_feedback.notification": None}),
        "interest_feedback.configuration",
        STARS,
        sides=("before", "after", "intent"),
    )
    content = with_values(
        content, "interest_feedback", {"feedback": kind}, sides=("before", "after", "intent")
    )
    return with_values(content, "interest_feedback.configuration", after, sides=("after", "intent"))


class TestCreation:
    def test_a_new_interest_says_its_topic_and_its_category(self) -> None:
        content = with_values(
            recorded("interests.create"),
            "interest_to_create.configuration",
            {"topic": "Astronomie", "category": "science"},
            sides=("after", "intent"),
        )
        spec = card(content)
        assert head(spec) == ("Ajouter un centre d’intérêt", BULB, Icons.INTERESTS)
        assert facts(spec) == [("Sujet", "Astronomie"), ("Catégorie", "Science")]
        assert warned(spec) == []

    def test_a_creation_that_is_not_the_commands_own_is_unavailable(self) -> None:
        assert unavailable(card({**recorded("interests.create"), "command_id": str(uuid4())}))


class TestUpdate:
    def test_a_change_reads_old_then_new_and_leaves_the_rest_unsaid(self) -> None:
        spec = card(_update(topic="Astrophysique", negative_signals=0))
        assert head(spec) == ("Modifier un centre d’intérêt", f"{CHANGED}{BULB}", Icons.EDIT)
        assert facts(spec) == [
            ("Sujet", "Astronomie → Astrophysique"),
            ("Signaux négatifs", "1 → 0"),
        ]
        assert warned(spec) == []

    def test_a_new_category_reads_in_the_interfaces_words(self) -> None:
        assert facts(card(_update(category="technology"))) == [
            ("Sujet", "Astronomie"),
            ("Catégorie", "Science → Technologie"),
        ]

    def test_an_update_that_changes_nothing_still_names_the_interest(self) -> None:
        assert facts(card(_update(topic="Astronomie"))) == [("Sujet", "Astronomie")]

    def test_a_value_asked_as_it_already_stands_is_still_said(self) -> None:
        assert facts(card(_update(topic="Astrophysique", positive_signals=3))) == [
            ("Sujet", "Astronomie → Astrophysique"),
            ("Signaux positifs", "3"),
        ]


class TestRemoval:
    def test_a_removal_names_the_interest_that_goes(self) -> None:
        spec = card(_removal("active"))
        assert head(spec) == ("Supprimer un centre d’intérêt", f"{REMOVED}{BULB}", Icons.DELETE)
        assert facts(spec) == [("Sujet", "Astronomie"), ("Catégorie", "Science")]
        assert warned(spec) == []

    def test_removing_a_blocked_topic_says_it_may_come_back(self) -> None:
        assert warned(card(_removal("blocked"))) == [
            "Ce sujet est bloqué : une fois supprimé, il pourra de nouveau t’être proposé."
        ]


class TestErasure:
    def test_an_erasure_counts_what_goes_by_category_and_by_status(self) -> None:
        spec = card(_erasure(blocked=2))
        assert head(spec) == (
            "Supprimer tous les centres d’intérêt",
            f"{REMOVED}{BULB}",
            Icons.DELETE,
        )
        assert facts(spec) == [
            ("Centres d’intérêt", "6"),
            ("Par catégorie", "Science (4), Technologie (2)"),
            ("Par état", "Actif (3), Bloqué (2), En sommeil (1)"),
        ]
        assert warned(spec) == [
            "Cette suppression est définitive.",
            "Les sujets bloqués pourront de nouveau t’être proposés.",
        ]

    def test_with_no_blocked_topic_nothing_is_said_of_blocks(self) -> None:
        assert warned(card(_erasure(blocked=0))) == ["Cette suppression est définitive."]


class TestFeedback:
    def test_a_liking_names_the_topic_and_what_it_moves(self) -> None:
        spec = card(_feedback("thumbs_up", positive_signals=5))
        assert head(spec) == (
            "Donner un avis sur un centre d’intérêt",
            f"{CHANGED}{BULB}",
            Icons.EDIT,
        )
        assert facts(spec) == [
            ("Sujet", "Astronomie"),
            ("Avis", "J'aime ce sujet"),
            ("Signaux positifs", "3 → 5"),
        ]

    def test_a_block_says_the_topic_will_no_longer_be_suggested(self) -> None:
        content = reshaped(
            _feedback("block"),
            {
                "before.interest_feedback.expected.status": "active",
                "after.interest_feedback.expected.status": "blocked",
                "intent.interest_feedback.expected.status": "blocked",
            },
        )
        assert facts(card(content)) == [
            ("Sujet", "Astronomie"),
            ("Avis", "Ne plus jamais suggérer"),
            ("État", "Actif → Bloqué"),
        ]

    def test_a_feedback_on_one_notification_says_which(self) -> None:
        one = recorded(
            "interests.feedback", {"before.interest_feedback.card_scope": "one_notification"}
        )
        labels = [label for label, _words in facts(card(one))]
        assert labels[0] == "Sujet" and "Notification du" in labels


class TestReactivation:
    def test_a_reactivation_names_the_topic_and_wakes_it(self) -> None:
        content = reshaped(
            recorded("interests.reactivate"),
            {
                "before.interest_to_reactivate.configuration.topic": "Astronomie",
                "intent.interest_to_reactivate.expected.configuration.topic": "Astronomie",
            },
        )
        spec = card(content)
        assert head(spec) == ("Réactiver un centre d’intérêt", f"{CHANGED}{BULB}", Icons.EDIT)
        assert facts(spec) == [("Sujet", "Astronomie"), ("État", "En sommeil → Actif")]
        assert warned(spec) == []


class TestExport:
    def test_an_export_says_how_much_leaves_and_in_which_format(self) -> None:
        content = with_values(
            recorded("interests.export"),
            "management_export",
            {"selected_count": 0, "format": "csv"},
            sides=("after", "intent"),
        )
        spec = card(content)
        assert head(spec) == ("Exporter tes centres d’intérêt", BULB, Icons.INTERESTS)
        assert facts(spec) == [("Centres d’intérêt", "0"), ("Format", "CSV")]
        assert warned(spec) == ["Le téléchargement démarre dans ton navigateur après confirmation."]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("operation", OPERATIONS)
def test_every_language_draws_the_card_in_its_own_words(language: Language, operation: str) -> None:
    spec = card(recorded(operation), language)
    assert spec.title == APPLICATION_CARD_TITLES[language][operation]
    assert len(spec.lines) >= 2 and speaks_its_language(spec)
