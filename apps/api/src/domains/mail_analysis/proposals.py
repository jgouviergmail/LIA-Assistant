"""What a brief proposes, and the references it answers with: kept only where they are true.

A model proposes ``kind`` (a creation, a reply) or ``kind:REF`` (a change to ONE record it was
shown, ``E1``, ``T2``, ``R1``; the creation of ONE thing the mail brings, ``I1``). What it cannot
be trusted with is held here, measured on the bench: a proposal on a record is kept only when
that record was LISTED and is of the kind the proposal changes — a model that names « T9 », or
changes a task through ``event_update``, proposes nothing —; a creation carries the thing it
creates (``items``) — the one it names, of its kind, or the first of its kind not proposed yet —,
so that its gesture opens prefilled; each proposal once, the most useful first, at most the
published number.

A reference is a handle, never a word a person reads: a rule in the prompt holds most models,
not all (one family wrote one in half its briefs, 2026-11-23), so what the prompt cannot
guarantee is repaired (:func:`without_refs`): a bracketed reference is taken out, a bare one
gives way to its record's title — whatever script surrounds it, never inside a longer one.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from src.core.constants import MAIL_ANALYSIS_ACTIONS_MAX, MAIL_ANALYSIS_REFUSED_PROPOSAL_MAX_CHARS
from src.domains.mail_analysis.items import MailItem
from src.domains.mail_analysis.records import Record, RecordKind
from src.domains.mail_analysis.vocabulary import MailNeed, MailProposal

#: What a mail calls for (the sort), as the proposal it becomes when no record is known.
CREATION_OF_NEED: Final[dict[MailNeed, MailProposal]] = {
    MailNeed.REPLY: MailProposal.REPLY,
    MailNeed.EVENT: MailProposal.EVENT_CREATE,
    MailNeed.TASK: MailProposal.TASK_CREATE,
    MailNeed.REMINDER: MailProposal.REMINDER_CREATE,
}
#: The kind of thing each creation makes of what the mail brings.
CREATES: Final[dict[MailProposal, MailNeed]] = {
    proposal: need for need, proposal in CREATION_OF_NEED.items() if need is not MailNeed.REPLY
}
#: The letter that names a thing the mail brings, as a brief is shown it (``I1``, ``I2``).
ITEM_REF: Final = "I"
#: The kind of record each change acts on; a proposal not listed here creates or answers.
ON_RECORD: Final[dict[MailProposal, RecordKind]] = {
    MailProposal.EVENT_UPDATE: "event",
    MailProposal.EVENT_DELETE: "event",
    MailProposal.TASK_UPDATE: "task",
    MailProposal.TASK_DELETE: "task",
    MailProposal.REMINDER_UPDATE: "reminder",
    MailProposal.REMINDER_DELETE: "reminder",
}
#: A reference standing alone: no letter or digit of a Latin word around it (« E10 », « SE1 »
#: are not « E1 »), whatever else — a Chinese character reads no word boundary.
_BEFORE_REF: Final = r"(?<![A-Za-z0-9])"
_AFTER_REF: Final = r"(?![A-Za-z0-9])"


@dataclass(frozen=True, slots=True)
class Proposal:
    """One thing a brief proposes to do now.

    Attributes:
        kind: What it is.
        record: The listed record it changes; None for a creation or a reply.
        item: The thing the mail brings that a creation makes; None for a change, a reply, or
            a creation of something the sort did not describe.
    """

    kind: MailProposal
    record: Record | None = None
    item: MailItem | None = None


def item_refs(items: Sequence[MailItem]) -> dict[str, MailItem]:
    """The things a mail brings, as a brief is shown them: ``I1``, ``I2``…"""
    return {f"{ITEM_REF}{index}": item for index, item in enumerate(items, start=1)}


def _read(written: str, by_ref: dict[str, Record], by_item: dict[str, MailItem]) -> Proposal | None:
    """One proposal as a model wrote it, or None when it is no proposal of ours."""
    kind_text, _, target = written.partition(":")
    try:
        kind = MailProposal(kind_text.strip().lower())
    except ValueError:
        return None
    ref = target.strip().upper()
    creates = CREATES.get(kind)
    if creates is not None and ref in by_item:
        item = by_item[ref]
        return Proposal(kind, item=item) if item.kind is creates else None
    if creates is not None and ref.startswith(ITEM_REF):
        return None  # a thing the mail was never shown to bring
    wanted = ON_RECORD.get(kind)
    if wanted is None:
        return Proposal(kind)
    record = by_ref.get(ref)
    return Proposal(kind, record) if record is not None and record.kind == wanted else None


def _bound(proposal: Proposal, items: Sequence[MailItem], kept: Sequence[Proposal]) -> Proposal:
    """A creation naming no thing, bound to the first of its kind not proposed yet."""
    creates = CREATES.get(proposal.kind)
    if creates is None or proposal.item is not None:
        return proposal
    taken = {other.item for other in kept}
    free = (item for item in items if item.kind is creates and item not in taken)
    return Proposal(proposal.kind, item=next(free, None))


def keep_proposals(
    raw: Sequence[str], records: Sequence[Record], items: Sequence[MailItem] = ()
) -> tuple[tuple[Proposal, ...], tuple[str, ...]]:
    """The proposals kept of a model's list, and the ones refused.

    Args:
        raw: What the model answered, each ``kind`` or ``kind:REF``.
        records: The records it was shown, numbered.
        items: What the mail brings, as it was shown (:func:`item_refs`).

    Returns:
        ``(kept, refused)``: kept proposals once each, in order, at most
        ``MAIL_ANALYSIS_ACTIONS_MAX``; the refused ones as the model wrote them, bounded.
    """
    by_ref = {record.ref: record for record in records}
    by_item = item_refs(items)
    kept: list[Proposal] = []
    refused: list[str] = []
    for answered in raw:
        written = answered.strip()
        proposal = _read(written, by_ref, by_item)
        if proposal is None:
            refused.append(written[:MAIL_ANALYSIS_REFUSED_PROPOSAL_MAX_CHARS])
            continue
        proposal = _bound(proposal, items, kept)
        if proposal not in kept:
            kept.append(proposal)
    return tuple(kept[:MAIL_ANALYSIS_ACTIONS_MAX]), tuple(refused)


def without_refs(
    summary: str, records: Sequence[Record], items: Sequence[MailItem] = ()
) -> tuple[str, int]:
    """A summary no reference reaches the screen in.

    Args:
        summary: The summary a model wrote.
        records: The records it was shown, numbered.
        items: What the mail brings, as it was shown.

    Returns:
        The summary without any listed reference, and how many were taken out.
    """
    titles = {record.ref: record.title for record in records if record.ref}
    titles |= {ref: item.title for ref, item in item_refs(items).items()}
    if not titles:
        return summary, 0
    refs = "|".join(re.escape(ref) for ref in sorted(titles, key=len, reverse=True))
    repaired = 0

    def removed(_match: re.Match[str]) -> str:
        nonlocal repaired
        repaired += 1
        return ""

    def named(match: re.Match[str]) -> str:
        nonlocal repaired
        repaired += 1
        return f'"{titles[match.group()]}"'

    # Round or square: a model that copies a reference copies its brackets too (2026-11-24).
    listed = rf"(?:{refs})(?:\s*[,;/&]\s*(?:{refs}))*"
    text = re.sub(rf"\s*(?:\({listed}\)|\[{listed}\])", removed, summary)
    text = re.sub(rf"{_BEFORE_REF}(?:{refs}){_AFTER_REF}", named, text)
    return " ".join(text.split()), repaired


def proposals_of_sort(needs: Sequence[MailNeed], items: Sequence[MailItem]) -> tuple[Proposal, ...]:
    """What a sort proposes when no brief read the reader's records: an answer when one is
    expected, then one creation per thing the mail brings — a need no item describes (a record
    an earlier version wrote) a creation that carries none.

    Args:
        needs: What the mail calls for, in order.
        items: What it brings.

    Returns:
        The proposals, the most useful first, at most ``MAIL_ANALYSIS_ACTIONS_MAX``.
    """
    proposals: list[Proposal] = []
    for need in needs:
        kind = CREATION_OF_NEED[need]
        described = [Proposal(kind, item=item) for item in items if item.kind is need]
        proposals += described or [Proposal(kind)]
    return tuple(proposals[:MAIL_ANALYSIS_ACTIONS_MAX])


__all__ = [
    "CREATES",
    "CREATION_OF_NEED",
    "ITEM_REF",
    "ON_RECORD",
    "Proposal",
    "item_refs",
    "keep_proposals",
    "proposals_of_sort",
    "without_refs",
]
