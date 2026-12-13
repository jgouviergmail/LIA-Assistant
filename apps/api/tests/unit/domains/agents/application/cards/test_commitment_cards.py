"""The cards of the commitment (open loop) operations, read as a person reads them.

Each case takes a real draft of the recorded corpus and sets the values it
speaks of, on every side the application derives from the command.
"""

from __future__ import annotations

import pytest

from src.core.i18n import Language
from src.core.i18n_application_cards import APPLICATION_CARD_TITLES
from src.domains.agents.application.setting_choices import setting_choices
from src.domains.agents.display.icons import Icons
from tests.unit.domains.agents.application.cards.drafts import recorded, with_values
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

HANDSHAKE = "\N{HANDSHAKE}"
OPERATIONS = ("open_loops.update", "open_loops.close")
#: 09:03 UTC on 15 January is 04:03 where the card is read (New York).
PROMISE = {
    "subject": "Envoyer le devis",
    "counterparty": "Alex",
    "due_hint": "2099-01-15T09:03:19Z",
}
DUE = "jeudi 15 janvier 2099 à 04:03"


def _stored(operation: str) -> dict[str, object]:
    content = with_values(recorded(operation), "open_loop", PROMISE, sides=("before", "after"))
    return with_values(content, "open_loop.expected", PROMISE, sides=("intent",))


def _update(changes: dict[str, object], **after: object) -> dict[str, object]:
    """A stored commitment (:data:`PROMISE`), what is asked of it and how it will stand."""
    content = with_values(_stored("open_loops.update"), "open_loop", after, sides=("after",))
    return with_values(content, "open_loop", {"changes": changes}, sides=("intent",))


def _closure(action: str, reason: str) -> dict[str, object]:
    content = with_values(
        _stored("open_loops.close"),
        "open_loop",
        {"status": "closed", "closed_reason": reason},
        sides=("after",),
    )
    return with_values(content, "open_loop.action", {"action": action}, sides=("intent",))


class TestUpdate:
    def test_a_new_wording_reads_old_then_new_beside_what_stays(self) -> None:
        spec = card(
            _update({"subject": "Envoyer le devis signé"}, subject="Envoyer le devis signé")
        )
        assert head(spec) == ("Modifier un engagement", f"{CHANGED}{HANDSHAKE}", Icons.EDIT)
        assert facts(spec) == [
            ("Engagement", "Envoyer le devis → Envoyer le devis signé"),
            ("Avec", "Alex"),
            ("Échéance", DUE),
        ]
        assert warned(spec) == []

    def test_a_deadline_that_is_dropped_says_nothing_is_left(self) -> None:
        spec = card(_update({"clear_due_hint": True}, due_hint=None))
        assert facts(spec)[-1] == ("Échéance", f"{DUE} → rien")

    def test_a_moved_deadline_reads_both_moments_in_the_readers_zone(self) -> None:
        moved = "2099-01-20T09:00:00Z"
        spec = card(_update({"due_hint": moved}, due_hint=moved))
        assert facts(spec)[-1] == ("Échéance", f"{DUE} → mardi 20 janvier 2099 à 04:00")


class TestClosure:
    def test_a_commitment_that_is_done_says_so(self) -> None:
        spec = card(_closure("done", "api"))
        assert head(spec) == ("Clore un engagement", HANDSHAKE, Icons.HANDSHAKE)
        assert facts(spec) == [
            ("Engagement", "Envoyer le devis"),
            ("Avec", "Alex"),
            ("Échéance", DUE),
            ("Clôture", "Fait"),
        ]
        assert warned(spec) == []

    def test_a_commitment_that_is_dropped_says_so(self) -> None:
        assert facts(card(_closure("dismissed", "dismissed")))[-1] == (
            "Clôture",
            "Plus d'actualité",
        )

    @pytest.mark.parametrize("language", LANGUAGES)
    def test_a_closure_reads_as_the_commitments_screen_names_it(self, language: Language) -> None:
        """« Fait », « Plus d'actualité »: the screen's own words (ADR-410), never a copy."""
        named = setting_choices()["open_loops.closure"][language]
        for action, reason in (("done", "api"), ("dismissed", "dismissed")):
            assert facts(card(_closure(action, reason), language))[-1][1] == named[reason]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("operation", OPERATIONS)
def test_every_language_draws_the_card_in_its_own_words(language: Language, operation: str) -> None:
    spec = card(recorded(operation), language)
    assert spec.title == APPLICATION_CARD_TITLES[language][operation]
    assert len(spec.lines) >= 2 and speaks_its_language(spec)
