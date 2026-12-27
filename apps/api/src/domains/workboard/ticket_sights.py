"""Every module that reads tickets through a visibility predicate DECLARES which sight it reads.

Two predicates answer « whose ticket is this » (``board_queries``):

- ``visible_predicate`` — the BOARD's sight: the tickets a person owns or holds,
  and, for an administrator of the instance, the ones the administration holds
  (ADR-276 amendment 2026-12-24);
- ``personal_predicate`` — the person's OWN tickets: owned, or held in their own
  name.

They differ for administrators only, and the difference is the owner's decision
(2026-12-22): what other accounts file in a built-in lane is on an
administrator's board, and stays out of their own assistant — it feeds neither
their portrait, nor their proactive discussions, nor their heartbeat.

Which sight a reader takes cannot be read from its file: it depends on whether
the reader SHOWS A BOARD the person opened, or DESCRIBES THE PERSON and speaks
to them unasked. So it is declared here, over a complete list, and a guard
(``test_ticket_sights_guard.py``) refuses a module that reads through either
predicate without an entry, a stale entry, and a module that reads another
sight than it declares. A new surface therefore chooses in the open.

The rule for a new entry:

- ``BOARD`` when the person asked to see or to act on their board: its page, its
  counts, a ticket's detail, the fence a write takes, a search by title;
- ``PERSONAL`` when the module tells the person something they did not ask for,
  or builds what a model reads about them: a portrait, a nudge, a briefing, a
  feed card, a count of « what you have ».

A reader that spells « owner or holder » by hand, without either predicate, is
PERSONAL by construction and is not listed: the administration's arm exists in
``visible_predicate`` alone.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Final


class Sight(StrEnum):
    """Which tickets a reader may see for a person."""

    #: What their board shows — the administration's tickets too, for an administrator.
    BOARD = "board"
    #: Their own: owned, or held in their own name.
    PERSONAL = "personal"


@dataclass(frozen=True, slots=True)
class TicketReader:
    """The sights one module reads, and why.

    Attributes:
        sights: Every sight the module reads through a predicate.
        reason: What it reads them for.
    """

    sights: frozenset[Sight]
    reason: str


_BOARD: Final = frozenset({Sight.BOARD})
_PERSONAL: Final = frozenset({Sight.PERSONAL})
_BOTH: Final = frozenset({Sight.BOARD, Sight.PERSONAL})

#: Module path → the sights it reads and why. Every reader, and nothing else.
TICKET_READERS: Final[dict[str, TicketReader]] = {
    "src.domains.workboard.repository": TicketReader(
        _BOTH,
        "the board's page, counts and search by title read the board; the heartbeat's "
        "nudges and their cooldown stamp, which speak to the person unasked, read their own "
        "tickets",
    ),
    "src.domains.workboard.category_repository": TicketReader(
        _BOARD,
        "counts the tickets of each category on the reader's board, the figure its lanes show",
    ),
    "src.domains.workboard.detail_queries": TicketReader(
        _BOARD,
        "opens a ticket the person asked for and re-checks a page they were shown: an "
        "administrator opens what the administration holds",
    ),
    "src.domains.workboard.mutation_fence": TicketReader(
        _BOARD,
        "locks the ticket a write names: whoever reads it on their board may act on it, "
        "within the rights the service then decides",
    ),
    "src.domains.workboard.link_queries": TicketReader(
        _BOTH,
        "the order around a ticket is read with the board's sight, a ticket out of it "
        "counted and never named; what a run inherits from the tickets before it is read "
        "from the holder's OWN tickets, so a run never reads what its account only sees as "
        "an administrator",
    ),
    "src.domains.workboard.summary_queries": TicketReader(
        _PERSONAL,
        "the dashboard card's figures and previews and the reasons a ticket needs the "
        "person: read by the briefing, the radio and a routine's condition, which speak to "
        "them unasked",
    ),
    "src.domains.workboard.portrait_source": TicketReader(
        _PERSONAL,
        "renders the person's tickets into their portrait, which a model reads as who they " "are",
    ),
    "src.domains.workboard.discussion_source": TicketReader(
        _PERSONAL,
        "offers the person's tickets to the proactive discussions, which open a "
        "conversation with them",
    ),
    "src.domains.feed.sources.workboard": TicketReader(
        _PERSONAL,
        "turns what others did on the person's tickets into cards of their feed",
    ),
    "src.domains.radio.readers.tickets": TicketReader(
        _PERSONAL,
        "reads the tickets closed today into the person's radio journal",
    ),
    "src.domains.capabilities.service": TicketReader(
        _PERSONAL,
        "counts the tickets the person has, for the map of what LIA holds for them",
    ),
    "src.domains.focus.export": TicketReader(
        _BOARD,
        "exports a Focus attempt while its source ticket is still on the exporter's board, "
        "the sight the attempt chose it with (`detail_queries.read_visible`)",
    ),
    "src.domains.training.export": TicketReader(
        _BOARD,
        "exports a Training attempt while its source ticket is still on the exporter's "
        "board, the sight the attempt chose it with (`detail_queries.read_visible`)",
    ),
}

__all__ = ["TICKET_READERS", "Sight", "TicketReader"]
