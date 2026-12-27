"""The verdict of a page's run: what is at fault, and which of two pages is the better one.

A run finds facts (``infrastructure.browser.framed_run``) and counts what the views show
of what the page is held to show (``run_check``). The verdict names what they MEAN, in a
closed vocabulary every reader shares: the note a writer is handed to correct its page,
the tool's result, the counters.

Three rules:

- **a fault is the page's**: it threw, froze, left, showed nothing, was refused something
  by its own policy, is wider than a phone, or does not show what it says it shows. Any of
  them sends the page back to its writer, once;
- **what could not be established is said, and judged as nothing**: a run cut short at its
  budget did not see everything, so nothing is « missing »; a run that did not happen (the
  check is off, the browser is away) judges nothing at all;
- **the better of two pages is the one with the lighter faults**: a page that throws is
  worse than one that only shows less, and a rewrite that gains nothing is not kept.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Final

from src.domains.interactive_pages.run_check import FieldShown, Held, Seen, Shows
from src.infrastructure.browser.framed_run import FramedRun


class PageDefect(StrEnum):
    """What a run found at fault in a page. Members are in the order they are told."""

    #: A script failed while the page loaded.
    LOAD_FAULT = "load_fault"
    #: A script failed when a control was pressed.
    PRESS_FAULT = "press_fault"
    #: The page stopped answering: it never finished loading, or a control froze it.
    STUCK = "stuck"
    #: A control made the frame leave the page.
    LEFT = "left"
    #: The page showed nothing when it loaded.
    BLANK = "blank"
    #: The frame's policy refused something the page tried to load or reach.
    BLOCKED = "blocked"
    #: The page's declaration names what its data does not have.
    UNKNOWN_FIELD = "unknown_field"
    #: The page does not show all it is held to show.
    MISSING = "missing"
    #: The page is wider than a phone's screen.
    OVERFLOW = "overflow"


class NotRun(StrEnum):
    """Why a page was not run."""

    #: The check is switched off on this deployment.
    DISABLED = "disabled"
    #: The browser could not run it: down, busy past the run's budget, or it failed.
    UNAVAILABLE = "unavailable"


#: The faults that make a page unusable, whatever else it shows.
_BREAKING: Final = frozenset(
    {
        PageDefect.LOAD_FAULT,
        PageDefect.PRESS_FAULT,
        PageDefect.STUCK,
        PageDefect.LEFT,
        PageDefect.BLANK,
    }
)
#: A directive of a content policy, as the frame's runtime names one. What the host heard
#: comes from the page: anything else is no directive.
_DIRECTIVE: Final = re.compile(r"[a-z][a-z-]{1,39}")
#: The most fields a result names as short of what the page is held to show.
_FIELDS_TOLD_MAX: Final = 20


@dataclass(frozen=True, slots=True)
class PageVerdict:
    """What the run of a page established.

    Attributes:
        ran: Whether the page was run.
        why_not: Why it was not (a ``NotRun`` value); empty for a page that was.
        defects: What is at fault, in the order of ``PageDefect``.
        faults_at_load: Script failures while the page loaded.
        faults_pressing: Script failures while its controls were pressed.
        blocked: The policy's directives that refused something.
        controls: How many controls the page has.
        pressed: How many presses the run made.
        settled: The run saw everything it looked for, or tried every control: what it
            did not see is not shown. False for a run that ended before that.
        shows: What the page says it shows of its data (a ``Shows`` value); empty for a
            page built on no data.
        fields: How much of each field its views show.
        unknown: The names its declaration wrote that the data does not have.
        chosen: The page shows the documents it chose, a part of the data or what its
            conditions keep: its result is told by those found in it.
        documents: How many documents its data holds.
        documents_whole: The places in the data of those its views show whole.
        documents_in_part: The places of those they show for certain, and not whole.
        documents_absent: How many have values of their own, none of which a view shows.
        seconds: How long the run took.
    """

    ran: bool
    why_not: str = ""
    defects: tuple[PageDefect, ...] = ()
    faults_at_load: int = 0
    faults_pressing: int = 0
    blocked: tuple[str, ...] = ()
    controls: int = 0
    pressed: int = 0
    settled: bool = False
    shows: str = ""
    fields: tuple[FieldShown, ...] = ()
    unknown: tuple[str, ...] = ()
    chosen: bool = False
    documents: int = 0
    documents_whole: tuple[int, ...] = ()
    documents_in_part: tuple[int, ...] = ()
    documents_absent: int = 0
    seconds: float = 0.0

    @classmethod
    def not_run(cls, reason: NotRun) -> PageVerdict:
        """The verdict of a run that did not happen: nothing is judged."""
        return cls(ran=False, why_not=reason.value)

    @property
    def values(self) -> int:
        """How many values the page's fields hold, each field's distinct values counted."""
        return sum(field.values for field in self.fields)

    @property
    def values_shown(self) -> int:
        """How many of them a view shows."""
        return sum(field.shown for field in self.fields)

    @property
    def needs_repair(self) -> bool:
        """Whether the run found the page at fault."""
        return bool(self.defects)

    def _rank(self) -> tuple[int, int, int, int]:
        """How heavy the faults are: what breaks the page, then what is not settled or shown."""
        breaking = sum(1 for defect in self.defects if defect in _BREAKING)
        missing = PageDefect.MISSING in self.defects
        return (
            breaking,
            0 if self.settled else 1,
            self.values - self.values_shown if missing else 0,
            len(self.defects) - breaking - missing,
        )

    def better_than(self, other: PageVerdict) -> bool:
        """Whether this page's faults are lighter than another's.

        Args:
            other: The verdict of the other page.

        Returns:
            True only for two pages that were run, and a strictly lighter verdict: a page
            nobody ran is never the better one, and neither is a rewrite that gains nothing.
        """
        return self.ran and other.ran and self._rank() < other._rank()

    def facts(self) -> dict[str, Any]:
        """The verdict as a result carries it: counts and names, never a word of the page."""
        if not self.ran:
            return {"ran": False, "why_not": self.why_not}
        facts: dict[str, Any] = {
            "ran": True,
            "defects": [defect.value for defect in self.defects],
            "faults": self.faults_at_load + self.faults_pressing,
            "blocked": list(self.blocked),
            "controls": self.controls,
            "pressed": self.pressed,
            "settled": self.settled,
        }
        if self.shows:
            short = [field for field in self.fields if field.shown < field.values]
            facts.update(
                shows=self.shows,
                values=self.values,
                values_shown=self.values_shown,
                fields_short=[
                    {"field": field.name, "values": field.values, "shown": field.shown}
                    for field in short[:_FIELDS_TOLD_MAX]
                ],
                documents=self.documents,
                documents_whole=len(self.documents_whole),
                documents_in_part=len(self.documents_in_part),
                documents_absent=self.documents_absent,
            )
        return facts


def _defects(
    found: FramedRun, held: Held | None, seen: Seen, blocked: tuple[str, ...]
) -> list[PageDefect]:
    """What a run that loaded its page found at fault, in no particular order."""
    explored = found.explored
    told = {
        PageDefect.LOAD_FAULT: found.faults_at_load > 0,
        PageDefect.PRESS_FAULT: found.faults > found.faults_at_load,
        PageDefect.STUCK: explored.stuck,
        PageDefect.LEFT: explored.left,
        PageDefect.BLANK: not found.rendered,
        PageDefect.BLOCKED: bool(blocked),
        PageDefect.OVERFLOW: found.overflow,
        PageDefect.UNKNOWN_FIELD: held is not None and bool(held.unknown),
        # A run that ended before its end did not see everything: nothing is missing.
        PageDefect.MISSING: explored.settled and seen.missing,
    }
    return [defect for defect, found_so in told.items() if found_so]


def judged(found: FramedRun, held: Held | None, seen: Seen, *, seconds: float) -> PageVerdict:
    """The verdict of one run.

    Args:
        found: What the run found.
        held: What the page is held to show; None for a page built on no data.
        seen: What its views showed of it.
        seconds: How long the run took.

    Returns:
        The verdict.
    """
    if not found.loaded:
        return PageVerdict(ran=True, defects=(PageDefect.STUCK,), seconds=seconds)
    blocked = tuple(name for name in found.blocked if _DIRECTIVE.fullmatch(name))
    faults = set(_defects(found, held, seen, blocked))
    return PageVerdict(
        ran=True,
        defects=tuple(defect for defect in PageDefect if defect in faults),
        faults_at_load=found.faults_at_load,
        faults_pressing=max(0, found.faults - found.faults_at_load),
        blocked=blocked,
        controls=found.explored.controls,
        pressed=found.explored.pressed,
        settled=found.explored.settled,
        shows=held.shows.value if held is not None else "",
        fields=seen.fields,
        unknown=held.unknown if held is not None else (),
        chosen=held is not None and held.chosen,
        documents=len(held.documents) if held is not None else 0,
        documents_whole=seen.documents_whole,
        documents_in_part=seen.documents_in_part,
        documents_absent=seen.documents_absent,
        seconds=seconds,
    )


__all__ = ["NotRun", "PageDefect", "PageVerdict", "Shows", "judged"]
