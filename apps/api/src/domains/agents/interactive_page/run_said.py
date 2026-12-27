"""What the result of a page says of its run (ADR-370 amendment 2026-12-24).

A written page is run before it is shown, and the verdict is SAID in every case: to the
model that asked for the page, as facts it can relay and act on (a revision, a caution),
and in the result's data for whoever reads it. No fault, a fault left in the page shown,
a correction made, a part shown on purpose, a run cut short, a run that did not happen:
each has its words, and none is a silence that would read as « checked and clean ».

Tool payload messages: technical English (ADR-256). Counts and names only; a field's name
comes from the data or from the writer's declaration and is told bounded, a value of the
data never is.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any, Final

from src.domains.interactive_pages.run_check import Shows
from src.domains.interactive_pages.service import ProducedPage
from src.domains.interactive_pages.verdict import NotRun, PageDefect, PageVerdict

#: The most names one sentence tells.
_NAMED_MAX: Final = 10

_NOT_RUN: Final[Mapping[str, str]] = {
    NotRun.DISABLED.value: "the check is switched off on this deployment",
    NotRun.UNAVAILABLE.value: "the browser was unavailable",
}


def _missing(verdict: PageVerdict) -> str:
    said = f"it shows {verdict.values_shown} of the {verdict.values} value(s) it is held to show"
    if verdict.documents_absent:
        said += (
            f", and {verdict.documents_absent} of its {verdict.documents} document(s) have "
            "none of their own values shown"
        )
    return said


#: How each fault a run finds is said. Every member of ``PageDefect`` has its words: a fault
#: nobody could say would be a page shown at fault in silence.
_FAULTS: Final[Mapping[PageDefect, Callable[[PageVerdict], str]]] = {
    PageDefect.LOAD_FAULT: lambda v: f"{v.faults_at_load} script failure(s) on load",
    PageDefect.PRESS_FAULT: lambda v: (
        f"{v.faults_pressing} script failure(s) when its controls are pressed"
    ),
    PageDefect.STUCK: lambda _: "it stops answering",
    PageDefect.LEFT: lambda _: "a control leaves the page",
    PageDefect.BLANK: lambda _: "it shows nothing on load",
    PageDefect.BLOCKED: lambda v: (
        f"its frame refused what it tried to load ({', '.join(v.blocked)})"
    ),
    PageDefect.UNKNOWN_FIELD: lambda v: (
        "its declaration names what the data does not have "
        f"({', '.join(v.unknown[:_NAMED_MAX])})"
    ),
    PageDefect.MISSING: _missing,
    PageDefect.OVERFLOW: lambda _: "it is wider than a phone's screen",
}


def _faults(verdict: PageVerdict) -> str:
    """The faults of a verdict, in the order they are told."""
    return "; ".join(_FAULTS[defect](verdict) for defect in verdict.defects)


def _part_shown(verdict: PageVerdict) -> str:
    """What is established of the part a page chose: the documents its views show.

    A part made of whole documents needs nobody to vouch for it: every value of theirs is
    there. Told as « nothing vouches that the part is whole », a page of three statements,
    complete, was announced as one to compare with the statements before relying on it (a
    real turn, 2026-12-25). Pieces of documents, or figures a code computed, stay unvouched.
    """
    whole, in_part = len(verdict.documents_whole), len(verdict.documents_in_part)
    if whole and not in_part:
        return f"every value of the {whole} document(s) it shows is text in its views."
    shown = (
        f"its views show {whole} document(s) whole and {in_part} in part (files_in_part)"
        if in_part
        else f"{verdict.values_shown} of the {verdict.values} value(s) of the data are text "
        "in its views"
    )
    return f"{shown}, and nothing vouches that the part is whole."


def _shown_of_the_data(verdict: PageVerdict) -> str:
    """What a page with no fault shows of its data; nothing for a page built on none."""
    if not verdict.shows:
        return ""
    if verdict.shows == Shows.PART:
        return (
            " It declares that it shows a part of the data, chosen or computed by its own "
            f"code: {_part_shown(verdict)}"
        )
    held = (
        "the fields its declaration names"
        if verdict.shows == Shows.FIELDS
        else f"every field of every record and every remark of its {verdict.documents} document(s)"
    )
    return f" Its views show every value it is held to show ({verdict.values}): {held}."


def _cut_short(verdict: PageVerdict) -> str:
    """What a run that ended on its budget established: its presses, and what they showed.

    A part is told as a run to its end tells it: what its views showed is established, and
    whether it is whole never was. Told « every value of 3 of its 50 documents was seen
    until then, the rest is not known », an answer warned that some values had not been
    confirmed under a page of 277 controls holding them all (a real turn, 2026-12-25).
    """
    tried = f"no fault in the {verdict.pressed} press(es) its budget allowed"
    if not verdict.shows:
        return f"{tried}, and what its {verdict.controls} control(s) do beyond those is not known."
    if verdict.shows == Shows.PART:
        return f"{tried}.{_shown_of_the_data(verdict)}"
    return (
        f"{tried}. {verdict.values_shown} of {verdict.values} value(s) were seen until then, "
        "the rest is not known."
    )


def _verdict_said(verdict: PageVerdict) -> str:
    """What the run of the page shown established."""
    if not verdict.ran:
        return (
            f" The page was not run before being shown ({_NOT_RUN[verdict.why_not]}): "
            "nothing is known of how it works."
        )
    if verdict.defects:
        return (
            f" The run before it was shown found the page at fault: {_faults(verdict)}. "
            "Tell the person what does not work; a revision can be asked for it."
        )
    if not verdict.settled:
        return f" It was run before being shown: {_cut_short(verdict)}"
    return (
        f" It was run before being shown, its {verdict.controls} control(s) pressed: no fault."
        + _shown_of_the_data(verdict)
    )


def run_said(page: ProducedPage) -> str:
    """What a page's result says of its run, for the model that asked for the page.

    Args:
        page: The page produced.

    Returns:
        The sentences to add to the result's message; empty for a page nobody ran just
        now (a page shown as it exists).
    """
    if page.run is None:
        return ""
    if page.found_first is None:
        return _verdict_said(page.run)
    if page.corrected:
        return (
            f" A first version was found at fault ({_faults(page.found_first)}) and "
            "corrected once by its writer: the page shown is the corrected one."
            + _verdict_said(page.run)
        )
    return (
        _verdict_said(page.run)
        + " Its writer was asked once to correct it and did not do better: the page shown "
        "is the first version."
    )


def run_facts(page: ProducedPage) -> dict[str, Any] | None:
    """The verdict as the result's data carries it.

    Args:
        page: The page produced.

    Returns:
        The facts of the run of the page shown, with what became of a correction when one
        was asked; None for a page nobody ran just now.
    """
    if page.run is None:
        return None
    facts = page.run.facts()
    if page.found_first is not None:
        facts["corrected"] = page.corrected
        facts["first_defects"] = [defect.value for defect in page.found_first.defects]
    return facts
