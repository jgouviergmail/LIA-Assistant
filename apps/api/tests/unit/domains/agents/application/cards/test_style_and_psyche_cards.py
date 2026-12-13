"""The cards of the writing-style and psyche operations, read as a person reads them.

Each case takes a real draft of the recorded corpus and sets the values it
speaks of.
"""

from __future__ import annotations

import pytest

from src.core.i18n import Language
from src.core.i18n_application_cards import APPLICATION_CARD_TITLES
from src.domains.agents.display.icons import Icons
from tests.unit.domains.agents.application.cards.drafts import SOMETHING, recorded, with_values
from tests.unit.domains.agents.application.cards.reading import (
    LANGUAGES,
    REMOVED,
    card,
    facts,
    head,
    speaks_its_language,
    warned,
)

pytestmark = pytest.mark.unit

PEN = "\N{WRITING HAND}\N{VARIATION SELECTOR-16}"
MASKS = "\N{PERFORMING ARTS}"
OPERATIONS = ("writing_style.learn", "writing_style.forget", "psyche.reset", "psyche.summary")
COUNTS = "Cette action appelle un modèle et compte dans ton usage."
VOICE_ONLY = "LIA apprend ta façon d’écrire, jamais le contenu de tes mails."
#: 09:30 UTC on 13 November is 04:30 where the card is read (New York).
LEARNED = {"learned_at": "2026-11-13T09:30:15+00:00", "mails_read": 12, "profile_learned": True}
LEARNED_ON = "vendredi 13 novembre 2026 à 04:30"
EVERYWHERE = ("before", "after", "intent")


class TestWritingStyle:
    def test_a_first_learning_says_what_it_reads_and_what_it_keeps_out(self) -> None:
        nothing_yet = recorded(
            "writing_style.learn", {"before.writing_style_learning.replaces": None}
        )
        content = with_values(
            nothing_yet, "writing_style_learning", {"mails_to_read": 12}, sides=EVERYWHERE
        )
        spec = card(content)
        assert head(spec) == ("Apprendre ton style d’écriture", PEN, Icons.NOTE)
        assert facts(spec) == [("Mails envoyés", "12")]
        assert warned(spec) == [VOICE_ONLY, COUNTS]

    def test_a_new_learning_says_which_one_it_replaces(self) -> None:
        again = recorded(
            "writing_style.learn", {"before.writing_style_learning.replaces": SOMETHING}
        )
        content = with_values(again, "writing_style_learning.replaces", LEARNED, sides=EVERYWHERE)
        assert facts(card(content))[-1] == ("Remplace le style du", LEARNED_ON)

    def test_forgetting_names_what_was_learned(self) -> None:
        content = with_values(
            recorded("writing_style.forget"),
            "writing_style_record",
            LEARNED,
            sides=("before", "intent"),
        )
        spec = card(content)
        assert head(spec) == ("Oublier ton style d’écriture", f"{REMOVED}{PEN}", Icons.DELETE)
        assert facts(spec) == [("Appris le", LEARNED_ON), ("Mails envoyés", "12")]
        assert warned(spec) == []


class TestPsyche:
    @pytest.mark.parametrize(
        ("level", "word", "effect"),
        [
            ("soft", "Légère", "Remet à zéro l’humeur, les émotions et les élans de LIA."),
            (
                "full",
                "Complète",
                "Remet à zéro l’humeur, les émotions, la relation, l’efficacité et le récit ; "
                "les traits de LIA sont conservés.",
            ),
            ("purge", "Purge", "Efface l’état de LIA et tout son historique."),
        ],
    )
    def test_a_reset_names_its_level_and_what_that_level_resets(
        self, level: str, word: str, effect: str
    ) -> None:
        spec = card(recorded("psyche.reset", {"before.psyche_reset.level": level}))
        assert head(spec) == ("Réinitialiser la psyché de LIA", MASKS, Icons.MOOD)
        assert facts(spec) == [("Niveau", word)]
        assert warned(spec) == [effect]

    def test_a_summary_says_its_language_and_that_it_is_paid_for(self) -> None:
        spec = card(recorded("psyche.summary", {"before.psyche_summary.language": "fr"}))
        assert head(spec) == ("Rédiger une synthèse de la psyché de LIA", MASKS, Icons.MOOD)
        assert facts(spec) == [("Langue", "Français")]
        assert warned(spec) == [COUNTS]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("operation", OPERATIONS)
def test_every_language_draws_the_card_in_its_own_words(language: Language, operation: str) -> None:
    spec = card(recorded(operation), language)
    assert spec.title == APPLICATION_CARD_TITLES[language][operation]
    assert len(spec.lines) >= 2 and speaks_its_language(spec)
