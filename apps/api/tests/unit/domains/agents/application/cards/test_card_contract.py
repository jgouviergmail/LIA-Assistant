"""The card contract bites: proven on readings that break it, and on one that keeps it."""

from __future__ import annotations

import pytest

from src.domains.agents.application.cards.model import CardReading
from src.domains.agents.drafts.card_spec import Block, Note, Row
from tests.unit.domains.agents.application.cards.contract import card_contract_breaches

pytestmark = pytest.mark.unit


def test_a_card_in_words_keeps_its_contract() -> None:
    reading = CardReading(
        lines=(
            Row("Rappel", "Appeler le dentiste (cabinet : 2e étage)"),
            Block("Texte", "Une ligne.\n\nUne autre : avec deux points."),
            Note("Toutes ses occurrences à venir sont supprimées."),
        ),
        unaccounted=(),
    )
    assert card_contract_breaches(reading) == []


def test_a_file_named_after_its_stored_identity_is_a_name_not_an_identifier() -> None:
    """What a file is called is what is sent: a name, even when it carries an id."""
    reading = CardReading(
        (Row("Pièce jointe", "generated_3f2b1c9a-5d4e-4f6a-8b7c-9d0e1f2a3b4c.png"),), ()
    )
    assert card_contract_breaches(reading) == []


def test_an_identifier_beside_words_is_still_an_identifier() -> None:
    reading = CardReading(
        (Row("Source", "Dossier 3f2b1c9a-5d4e-4f6a-8b7c-9d0e1f2a3b4c.png ici"),), ()
    )
    assert card_contract_breaches(reading)


@pytest.mark.parametrize(
    ("reading", "breach"),
    [
        (CardReading((Row("Nom", "Ada"),), ("thing.limit",)), "a change nobody declared"),
        (
            CardReading((Row("Rappel", '{"content": "Appeler"}'),), ()),
            "a JSON fragment shown to the person",
        ),
        (
            CardReading((Row("Liste", '["a", "b"]'),), ()),
            "a JSON fragment shown to the person",
        ),
        (
            CardReading((Note("Rappel 3f2b1c9a-5d4e-4f6a-8b7c-9d0e1f2a3b4c"),), ()),
            "an identifier shown to the person",
        ),
    ],
    ids=["unaccounted", "json object", "json list", "identifier"],
)
def test_a_breach_is_named(reading: CardReading, breach: str) -> None:
    assert [found for found in card_contract_breaches(reading) if found.startswith(breach)]
