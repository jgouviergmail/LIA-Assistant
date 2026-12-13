"""Every declared card a test of this suite renders keeps the card contract (ADR-410).

The contract tests of each family build the envelopes the application really
asks a person to approve — over a hundred of them. Reading each through its
declared view IS the corpus: whatever one of these tests renders must account
for every change and show neither JSON nor an identifier
(``cards/contract.py``). A family whose views are declared is held to it from
that moment, by the tests it already has.

A test that reads a deliberately incomplete declaration asks for the
``undeclared_card`` fixture.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping

import pytest

from src.domains.agents.application.cards import door
from src.domains.agents.application.cards.model import CardContext, CardReading, View
from tests.unit.domains.agents.application.cards.contract import card_contract_breaches


@pytest.fixture
def undeclared_card() -> None:
    """Opt out of the card contract: this test reads an incomplete declaration on purpose."""


@pytest.fixture(autouse=True)
def _declared_cards_keep_their_contract(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    if "undeclared_card" in request.fixturenames:
        yield
        return
    breaches: list[str] = []
    read_card = door.read_card

    def held_to_the_contract(
        view: View,
        before: Mapping[str, object],
        after: Mapping[str, object],
        context: CardContext,
        *,
        command: Mapping[str, object] | None = None,
    ) -> CardReading:
        reading = read_card(view, before, after, context, command=command)
        breaches.extend(card_contract_breaches(reading))
        return reading

    monkeypatch.setattr(door, "read_card", held_to_the_contract)
    yield
    assert not breaches, f"A declared card broke its contract: {breaches}"
