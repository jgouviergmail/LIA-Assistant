"""A browsing task that goes on after the person's answer: what it is told, what it returns.

A task that held an act is invoked again once the person confirmed it and it ran
(``call_resume``, ADR-059 amendment (k)) — never for an act refused or failed, which the
engine tells itself. Its texts come from ``prompts/v1/browser_journey_lines.txt``:

- :func:`task_told` — what the browser agent reads as its task: the task itself on a first
  invocation; once the act ran, the task as first asked, then, as data, what the earlier
  parts reported and the acts confirmed;
- :func:`restated` — the answer of a part that went on, after what the earlier parts found:
  it replaces the earlier result, so nothing they found may be lost with it;
- :func:`journey_end` and :func:`cut_short` — what closes that answer, or its failure.

What a part reported quotes pages, and a control's label is a page's own text: both reach
a model inside an external-content block, never inside an instruction; what LIA states of
the journey itself comes after that block.
"""

from __future__ import annotations

from functools import cache

from src.core.external_content import wrap_external_content
from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.domains.agents.drafts.models import is_persons_own_act
from src.domains.agents.tools.call_resume import CallResume, SettledAct

__all__ = ["cut_short", "journey_end", "restated", "task_told"]

#: What names the block in its external-content envelope.
_SOURCE = "browser_task"
_SOURCE_TYPE = "browser_page"


@cache
def _lines() -> dict[str, str]:
    return dict(parse_prompt_sections(read_prompt_file("browser_journey_lines"), 2))


def task_told(record: CallResume | None, task: str) -> str:
    """The task a part runs: as asked, or going on from the page its confirmed act led to.

    Args:
        record: The call's record, None on a first invocation; its last acts all done.
        task: The task as it was asked.

    Returns:
        The task; for a part that goes on, the instruction, then the earlier parts'
        reports and their acts as external content.
    """
    if record is None:
        return task
    instruction = _lines()[_named("resume_task", record)].format(
        task=str(record.arguments.get("task") or "")
    )
    return f"{instruction}\n\n{_block(_journal(record))}"


def restated(record: CallResume | None, final: str) -> str:
    """What the earlier parts reported, then this part's answer — each under its heading.

    Args:
        record: The call's record, None on a first invocation.
        final: What the part that just ran answered.
    """
    if record is None:
        return final
    lines = _lines()
    after = lines[_named("part_after", record)]
    told = (lines["part_before"], *_journal(record), after, final)
    return "\n\n".join(part for part in told if part)


def journey_end(record: CallResume | None) -> str:
    """What follows the answer of a part that went on and asks nothing more.

    Args:
        record: The call's record, None on a first invocation (nothing follows).
    """
    return "" if record is None else f"\n\n{_lines()['journey_end']}"


def cut_short(record: CallResume | None) -> str:
    """What a failure of a part that went on adds: the confirmed act ran, and what was found.

    The failed part replaces the earlier result, and a model told only « the task failed »
    would tell the person nothing was done — after an act they confirmed was performed.

    Args:
        record: The call's record, None on a first invocation (nothing is added).
    """
    if record is None:
        return ""
    return f" {_lines()[_named('resumed_cut', record)]}\n\n{_block(_journal(record))}"


def _named(line: str, record: CallResume) -> str:
    """A line's name for what the record's last part asked: an act of LIA's, or the person's hands.

    A page handed to the person (ADR-403) was not « confirmed and performed »: they acted
    on it themself and gave it back, and the lines that say so carry the ``_hands`` suffix.
    """
    acts = record.last_acts
    by_hands = bool(acts) and all(is_persons_own_act(act.draft_type) for act in acts)
    return f"{line}_hands" if by_hands else line


def _journal(record: CallResume) -> list[str]:
    """Each part's report followed by what was done after it: an act performed, a page given back."""
    told: list[str] = []
    for part in record.rounds:
        told.append(part.report)
        told.extend(_done_line(act) for act in part.acts if act.outcome == "done")
    return told


def _done_line(act: SettledAct) -> str:
    """One thing done between two parts, as the block states it."""
    site = str(act.content.get("site") or "")
    if is_persons_own_act(act.draft_type):
        return _lines()["resume_hands"].format(site=site)
    return _lines()["resume_act"].format(
        label=str(act.content.get("label") or ""), site=site, url=str(act.result.get("url") or "")
    )


def _block(told: list[str]) -> str:
    return wrap_external_content("\n\n".join(part for part in told if part), _SOURCE, _SOURCE_TYPE)
