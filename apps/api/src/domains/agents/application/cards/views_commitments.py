"""The cards of the commitment operations (ADR-410).

A commitment (an open loop) is what was promised, to whom, and by when. Only
its wording and its deadline are editable — its other party and its direction
describe another commitment, never a correction of this one. Closing one says
how: done, or no longer relevant.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from src.domains.agents.application.cards.model import Fact, Kind, Nature, View
from src.domains.agents.display.icons import Icons

_FAMILY: Final = "commitment"
_LOOP: Final = "open_loop"

#: What every commitment card says: the promise, the other party, the deadline.
_COMMITMENT: Final = (
    Fact(f"{_LOOP}.subject", "card.label.commitment", Kind.BLOCK),
    Fact(f"{_LOOP}.counterparty", "card.label.counterparty", icon=Icons.PERSON),
    Fact(f"{_LOOP}.due_hint", "card.label.due_hint", Kind.MOMENT),
)

COMMITMENT_VIEWS: Final[Mapping[str, View]] = {
    "open_loops.update": View(nature=Nature.UPDATE, family=_FAMILY, facts=_COMMITMENT),
    "open_loops.close": View(
        nature=Nature.RUN,
        family=_FAMILY,
        facts=(
            *_COMMITMENT,
            Fact(
                f"{_LOOP}.closed_reason",
                "card.label.closure",
                Kind.CHOICE,
                choices="open_loops.closure",
                icon=Icons.TASK,
            ),
        ),
        hidden={f"{_LOOP}.status": "said by the closure's own row and by the card's title"},
    ),
}
