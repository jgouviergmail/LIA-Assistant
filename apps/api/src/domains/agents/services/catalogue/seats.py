"""How a planner catalogue seats its tools under its cap: by relevance first.

ADR-293 amendment 2026-11-15. Both catalogue strategies group the detected
domains' tools by domain, give every domain one seat, then fill the remaining
seats domain by domain until the cap. Each domain's list was in REGISTRATION
order, so a domain's seat went to whichever of its tools was registered first
and the cap cut by position. Measured during the ADR-390 qualification (E06,
« what day must I return the books, and what weather that day? »): five
domains for a ten-seat cap, the reminder domain seated by its write tool while
its reader, four times as relevant by the router's own scores, fell under the
cap behind four weather tools, and the planner, offered no reader of
reminders, read the tasks.

The router has already paid for the scores (ADR-293: one embedding, two
readers). Within a domain the tools are taken by descending score; a tie keeps
registration order (the sort is stable). The domains keep the analyzer's order:
which domain is seated, and filled, first is unchanged.

A turn the selector did NOT score (no English pivot, selector not ready, an
embedding failure) has no relevance to read (native semantics lot 6, measured
on the 2026-11-29 countercheck and the held-out corpus): seated by registration
order with the first domain draining the cap, « send an email to the contact »
was offered every contact tool and never ``send_email_tool``, even in panic
mode. Within each domain such a turn now takes the tools of the category its
intent names first (``search`` for a question, ``send`` for a sending...),
registration order otherwise; the normal strategy also gives it the panic cap,
since without relevance nothing else tells the planner's menu which tools to
drop. The closure still re-adds the source of every required handle.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Final, NamedTuple

#: One candidate of a domain: its catalogue entry and its tool category.
_Candidate = tuple[dict[str, Any], str]

#: The tool category an analyzer intent (``IMMEDIATE_INTENTS``) names; ``chat`` names none.
INTENT_CATEGORIES: Final[Mapping[str, str]] = {
    "search": "search",
    "list": "search",
    "detail": "search",
    "create": "create",
    "update": "update",
    "delete": "delete",
    "send": "send",
}


class CatalogueSeats(NamedTuple):
    """The tools a catalogue seated, with the domains and categories they cover."""

    tools: list[dict[str, Any]]
    domains_included: set[str]
    categories_included: set[str]


def _by_relevance(
    candidates: Sequence[_Candidate], scores: Mapping[str, float]
) -> list[_Candidate]:
    """A domain's candidates, most relevant first; equal scores keep their order."""
    return sorted(candidates, key=lambda candidate: -scores.get(candidate[0]["name"], 0.0))


def _by_intent(candidates: Sequence[_Candidate], intent: str | None) -> list[_Candidate]:
    """A domain's candidates, those of the intent's category first, otherwise in order."""
    wanted = INTENT_CATEGORIES.get(intent or "")
    return sorted(candidates, key=lambda candidate: candidate[1] != wanted)


def seat_tools(
    tools_by_domain: Mapping[str, Sequence[_Candidate]],
    scores: Mapping[str, float],
    max_tools: int,
    *,
    intent: str | None = None,
) -> CatalogueSeats:
    """Seat every domain's first-ranked tool, then fill each domain in rank order.

    A scored turn ranks each domain by relevance; a turn nobody scored ranks it by
    the category its intent names, registration order otherwise.

    Args:
        tools_by_domain: Each domain's candidates in registration order, the
            domains in the analyzer's order.
        scores: The router's calibrated score per tool name; a tool it did not
            score counts as 0. Empty: the turn was not scored.
        max_tools: The catalogue cap.
        intent: The analyzer's immediate intent, read only by an unscored turn.

    Returns:
        The seated tools in catalogue order, the domains that got a seat and
        the categories of every seated tool.
    """
    ranked = (
        {domain: _by_relevance(tools, scores) for domain, tools in tools_by_domain.items()}
        if scores
        else {domain: _by_intent(tools, intent) for domain, tools in tools_by_domain.items()}
    )
    seats = _seat_each_domain(ranked, max_tools)
    for tools in ranked.values():
        for tool, category in tools[1:]:
            if len(seats.tools) >= max_tools:
                break
            seats.tools.append(tool)
            seats.categories_included.add(category)
    return seats


def _seat_each_domain(ranked: Mapping[str, Sequence[_Candidate]], max_tools: int) -> CatalogueSeats:
    """One seat per domain, its first-ranked tool, in the analyzer's order, under the cap."""
    seats = CatalogueSeats(tools=[], domains_included=set(), categories_included=set())
    for domain, tools in ranked.items():
        if tools and len(seats.tools) < max_tools:
            tool, category = tools[0]
            seats.tools.append(tool)
            seats.domains_included.add(domain)
            seats.categories_included.add(category)
    return seats


__all__ = ["INTENT_CATEGORIES", "CatalogueSeats", "seat_tools"]
