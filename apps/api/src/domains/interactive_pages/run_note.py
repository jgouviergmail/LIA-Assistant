"""What the run of a page tells its writer (ADR-370 amendment 2026-12-24).

A page found at fault goes back to its writer once. What it reads after the request is
this note: the faults of the verdict, each by its facts. Counts and names, never a value
of the data and never a word of the page — a writer handed values to copy copies some and
leaves the rest (measured 2026-12-23), and what a page says is data, not an instruction.

Its words live in a versioned lines file (ADR-284); this module only fills them.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Final

from src.domains.interactive_pages.prompts import load_page_run_lines
from src.domains.interactive_pages.run_check import Shows
from src.domains.interactive_pages.verdict import PageDefect, PageVerdict

#: The most fields and names one note tells: a page short of sixty fields is told the
#: first twenty, which is what its writer needs to see the pattern.
_NAMED_MAX: Final = 20
_SUB: Final = "  "


def _missing(verdict: PageVerdict, lines: Mapping[str, str]) -> list[str]:
    """What a page does not show of what it is held to show, field by field."""
    held = lines["held_fields" if verdict.shows == Shows.FIELDS else "held_everything"]
    told = [lines["missing"].format(held=held, shown=verdict.values_shown, values=verdict.values)]
    short = [field for field in verdict.fields if field.shown < field.values]
    told.extend(
        _SUB
        + lines["missing_field"].format(field=field.name, shown=field.shown, values=field.values)
        for field in short[:_NAMED_MAX]
    )
    if verdict.documents_absent:
        told.append(
            _SUB
            + lines["missing_documents"].format(
                absent=verdict.documents_absent, documents=verdict.documents
            )
        )
    return told


def _told(defect: PageDefect, verdict: PageVerdict, lines: Mapping[str, str]) -> list[str]:
    """The lines of one fault."""
    line = lines[defect.value]
    if defect is PageDefect.MISSING:
        return _missing(verdict, lines)
    if defect is PageDefect.LOAD_FAULT:
        return [line.format(count=verdict.faults_at_load)]
    if defect is PageDefect.PRESS_FAULT:
        return [line.format(count=verdict.faults_pressing, controls=verdict.controls)]
    if defect is PageDefect.BLOCKED:
        return [line.format(directives=", ".join(verdict.blocked))]
    if defect is PageDefect.UNKNOWN_FIELD:
        return [line.format(names=", ".join(verdict.unknown[:_NAMED_MAX]))]
    return [line]


def repair_note(verdict: PageVerdict) -> str:
    """The note a writer reads to correct the page a run found at fault.

    Args:
        verdict: The verdict of the run.

    Returns:
        What was done, each fault by its facts, and what is asked: the same page,
        corrected of exactly that.
    """
    lines = load_page_run_lines()
    told = [lines["head"]]
    for defect in verdict.defects:
        told.extend(_told(defect, verdict, lines))
    told.append(lines["tail"])
    if verdict.shows:
        told.append(lines["tail_data"])
    return "\n".join(told)
