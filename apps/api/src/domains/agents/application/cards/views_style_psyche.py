"""The cards of the writing-style and psyche operations (ADR-410).

Two small families about how LIA sounds. Learning the person's writing style
reads their sent e-mails and calls a model: the card says how many it reads,
which earlier learning it replaces, and that only the voice is learned. A reset
of LIA's psyche has three levels that reset different things — a row cannot
show a whole numeric state, so the level's own sentence says what goes.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from src.domains.agents.application.cards.model import (
    Consequence,
    Fact,
    Kind,
    Nature,
    View,
    said_when_it_is,
)
from src.domains.agents.display.icons import Icons

_STYLE: Final = "writing_style"
_PSYCHE: Final = "psyche"

_LEARNING: Final = "writing_style_learning"
_RECORD: Final = "writing_style_record"
_RESET: Final = "psyche_reset"
_SUMMARY: Final = "psyche_summary"

#: Said of every act that calls a model once confirmed.
_COUNTS_IN_USAGE: Final = Consequence("card.note.counts_in_usage")


def _reset_effect(level: str, icon: str = Icons.INFO) -> Consequence:
    """What one level of reset does, said when the reset is of that level."""
    return Consequence(f"card.note.psyche_{level}", f"{_RESET}.level", said_when_it_is(level), icon)


STYLE_AND_PSYCHE_VIEWS: Final[Mapping[str, View]] = {
    "writing_style.learn": View(
        nature=Nature.RUN,
        family=_STYLE,
        facts=(
            Fact(f"{_LEARNING}.mails_to_read", "card.label.sent_mails", icon=Icons.EMAIL),
            Fact(f"{_LEARNING}.replaces.learned_at", "card.label.replaces_style_of", Kind.MOMENT),
        ),
        consequences=(Consequence("card.note.style_not_facts"), _COUNTS_IN_USAGE),
    ),
    "writing_style.forget": View(
        nature=Nature.DELETE,
        family=_STYLE,
        facts=(
            Fact(f"{_RECORD}.learned_at", "card.label.learned_on", Kind.MOMENT),
            Fact(f"{_RECORD}.mails_read", "card.label.sent_mails", icon=Icons.EMAIL),
        ),
    ),
    "psyche.reset": View(
        nature=Nature.RUN,
        family=_PSYCHE,
        facts=(Fact(f"{_RESET}.level", "card.label.level", Kind.CHOICE, choices="psyche_reset"),),
        hidden={
            f"{_RESET}.values": "LIA's numeric state: the level's own sentence says what it resets",
            f"{_RESET}.history": "the trace a reset leaves in the history, or the history it erases",
            f"{_RESET}.states": "whether a state stands: a purge removes it, as its sentence says",
        },
        consequences=(
            _reset_effect("soft"),
            _reset_effect("full"),
            _reset_effect("purge", Icons.WARNING),
        ),
    ),
    "psyche.summary": View(
        nature=Nature.RUN,
        family=_PSYCHE,
        facts=(
            # The interface's own names of the languages (``setting_choices.json``).
            Fact(f"{_SUMMARY}.language", "card.label.language", Kind.CHOICE, choices="language"),
        ),
        consequences=(_COUNTS_IN_USAGE,),
        # The summary written: when the confirmed act is the whole turn, its
        # result card is the answer, and a summary it did not read is never seen.
        returned=(Fact("psyche_summary.summary", "card.label.summary", Kind.PROSE),),
    ),
}
