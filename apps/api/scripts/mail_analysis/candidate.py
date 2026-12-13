"""The bench's view of production: a corpus case in, what the table would hold out.

MEASURED AGAINST PRODUCTION since lot L5 (2026-11-24): the prompts, the schemas and the rules
are production's (``src/domains/mail_analysis``: ``sort``, ``brief``, ``rules``, ``proposals``,
``appointment``). This module only TRANSLATES — a corpus case into what production reads
(``MailForModel``, ``SortContext``, ``MailContext``), and what production keeps into the shape
the bench judges (:class:`Kept`: the strings a label is compared to) — so that what is measured
is what ships, and a prompt tuned is tuned where it runs.

Two designs were measured and left, and are no longer asked: the ONE call (two calls pass the
acceptance for three families of five, one call for one, at the same cost), and the sort told
who the sender is (the line changed no category: the sort is told nothing of its sender).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Final

from src.core.constants import MAIL_ANALYSIS_BODY_TOKENS
from src.domains.mail_analysis.appointment import collisions as production_collisions
from src.domains.mail_analysis.brief import MailBrief, render_brief_prompt
from src.domains.mail_analysis.brief import settle_brief as production_settle_brief
from src.domains.mail_analysis.context import MailContext
from src.domains.mail_analysis.labels import NO_LABELS, OwnLabels
from src.domains.mail_analysis.mail_block import (
    AttachmentFacts,
    DocumentText,
    MailForModel,
    mail_for_model,
)
from src.domains.mail_analysis.mail_block import mail_text as production_mail_text
from src.domains.mail_analysis.proposals import CREATION_OF_NEED, Proposal, keep_proposals
from src.domains.mail_analysis.records import Record as ProductionRecord
from src.domains.mail_analysis.records import RecordKind
from src.domains.mail_analysis.rules import SILENT_NATURES as PRODUCTION_SILENT
from src.domains.mail_analysis.rules import (
    addressing,
    day_of,
    days_to_read,
    pressing,
    read_moment,
    read_start,
    same_amount,
    stated_amount,
)
from src.domains.mail_analysis.rules import displayed_category as production_category
from src.domains.mail_analysis.sender import MailSender, SenderContext
from src.domains.mail_analysis.sort import (
    MailSort,
    SortContext,
    SortedMail,
    render_sort_prompt,
    settle_sort,
)
from src.domains.mail_analysis.sources import Section
from src.domains.mail_analysis.vocabulary import (
    MailCategory,
    MailNature,
    MailNeed,
    MailPriority,
    SummaryFallback,
)

NATURES: Final = tuple(member.value for member in MailNature)
PRIORITIES: Final = tuple(member.value for member in MailPriority)
#: The six categories the table shows, the most pressing first.
CATEGORIES: Final = tuple(member.value for member in MailCategory)
#: What a mail may call for, and the proposal each becomes when no record is known.
NEEDS: Final[dict[str, str]] = {need.value: CREATION_OF_NEED[need].value for need in MailNeed}
CREATIONS: Final = tuple(NEEDS.values())
SILENT_NATURES: Final = tuple(nature.value for nature in PRODUCTION_SILENT)
BODY_TOKENS: Final = MAIL_ANALYSIS_BODY_TOKENS
_KINDS: Final[dict[str, RecordKind]] = {"E": "event", "T": "task", "R": "reminder"}
_SPAN: Final = re.compile(r"^(\d{4}-\d{2}-\d{2}) (\d{2}):(\d{2})(?:–(\d{2}):(\d{2}))?$")
_STAMP: Final = "%Y-%m-%d %H:%M"


@dataclass(frozen=True)
class Record:
    """One of the reader's records a corpus mail may concern, as the corpus writes it.

    Attributes:
        ref: The reference a model is shown and answers with (``E1``, ``T2``, ``R1``).
        when: Its start (``YYYY-MM-DD HH:MM``, a span ``…–HH:MM`` for an event), its due date
            or its time, as shown.
        title: Its title.
        who: Who it involves, when the record says.
    """

    ref: str
    when: str
    title: str
    who: str = ""


@dataclass(frozen=True)
class Kept:
    """What production kept of one answer, in the words a label is compared to.

    Attributes:
        nature: What the mail is to its reader; empty for a brief, which says none.
        priority: How much it presses on the day it arrives (``rules.pressing``); empty for a
            brief.
        category: The category shown; empty for a brief.
        summary: The words shown on the row.
        deadline: An ISO date, or nothing.
        actions: The proposals kept, in order, each ``kind`` or ``kind:REF``.
        dropped: The proposals refused, as the model wrote them.
        bill: The billing fields kept, the empty ones left out.
        amount_refused: The model answered an amount the mail does not write.
        bill_cleared: The model answered billing fields for a mail it called noise.
        refs_repaired: The references the model wrote in the summary, taken out of it.
        event_start: The start of the appointment the mail sets or moves, when it gives a time.
        event_on: That appointment's day, with or without a time (ISO), or nothing.
        event_was: Its earlier start, or its day alone, when the mail moves or cancels it.
        collides: The listed events that appointment would overlap, COMPUTED.
        copy_settled: An « action » for a reader only in copy, asked nothing, read as information.
        pay_settled: A « billing » for money to pay by hand, read as an action.
        start_refused: A start, or an earlier start, that cannot be was refused.
        language_fallback: The brief was not in the reader's language: production shows the
            sort's summary instead (the brief is measured apart from the sort: none is kept).
        label: The reader's own label the sort proposes, under their spelling; empty for none.
    """

    nature: str = ""
    priority: str = ""
    category: str = ""
    summary: str = ""
    deadline: str = ""
    actions: tuple[str, ...] = ()
    dropped: tuple[str, ...] = ()
    bill: Mapping[str, str] = field(default_factory=dict)
    amount_refused: bool = False
    bill_cleared: bool = False
    refs_repaired: int = 0
    event_start: str = ""
    event_on: str = ""
    event_was: str = ""
    collides: tuple[str, ...] = ()
    copy_settled: bool = False
    pay_settled: bool = False
    start_refused: bool = False
    language_fallback: bool = False
    label: str = ""


def displayed_category(nature: str, priority: str) -> str:
    """The category the table shows for a pair of the axes (production's derivation)."""
    return production_category(MailNature(nature), MailPriority(priority)).value


def to_mail(mail: Mapping[str, Any]) -> MailForModel:
    """A corpus mail (``corpus.as_mail``) as production hands it to a model."""
    attachments = [
        AttachmentFacts(str(item["filename"]), str(item["mimeType"]), int(item["size"]))
        for item in mail.get("attachments") or []
    ]
    text = str(mail.get("attachment_text") or "")
    document = DocumentText(attachments[0].name, text) if text and attachments else None
    return mail_for_model(
        mail,
        message_id=str(mail.get("id") or ""),
        sent=str(mail.get("date") or ""),
        attachments=attachments,
        document=document,
    )


def mail_text(mail: Mapping[str, Any]) -> str:
    """Everything of a corpus mail an amount may be written in (production's reading)."""
    return production_mail_text(to_mail(mail))


def _sort_context(
    mail: Mapping[str, Any],
    *,
    reader_name: str,
    language: str,
    today: date,
    now: str,
    own_address: str,
    conversation: Sequence[str],
    labels: OwnLabels = NO_LABELS,
) -> SortContext:
    seen = addressing(str(mail.get("to") or ""), str(mail.get("cc") or ""), own_address)
    return SortContext(
        reader_name=reader_name,
        language=language,
        today=today,
        now=now,
        addressing=seen,
        conversation=Section("used", tuple(conversation)) if conversation else Section("empty"),
        labels=labels,
    )


def _span(when: str) -> tuple[datetime | None, datetime | None]:
    match = _SPAN.match(when)
    if match is None:
        return None, None
    day, start_hour, start_minute, end_hour, end_minute = match.groups()
    start = datetime.fromisoformat(f"{day}T{start_hour}:{start_minute}")
    end = datetime.fromisoformat(f"{day}T{end_hour}:{end_minute}") if end_hour else None
    return start, end


def production_records(records: Sequence[Record]) -> tuple[ProductionRecord, ...]:
    """The corpus records as production's, their references kept as the corpus writes them."""
    converted = []
    for record in records:
        kind = _KINDS[record.ref[0]]
        start, end = _span(record.when) if kind != "task" else (None, None)
        converted.append(
            ProductionRecord(
                kind=kind,
                when=record.when,
                title=record.title,
                who=record.who,
                start=start,
                end=end if kind == "event" else None,
                target=record.ref,
                ref=record.ref,
            )
        )
    return tuple(converted)


def _section(records: Sequence[ProductionRecord], kind: str) -> Section[ProductionRecord]:
    found = tuple(record for record in records if record.kind == kind)
    return Section("used" if found else "empty", found)


def _mail_context(
    sender: Mapping[str, Any] | None,
    thread: Sequence[str],
    records: Sequence[ProductionRecord],
) -> MailContext:
    """What the brief reads, as a corpus case states it: the sender known by address."""
    known = (
        SenderContext("used", MailSender("contact", str(sender.get("person") or "")), sender)
        if sender
        else SenderContext("empty", MailSender("unknown"))
    )
    return MailContext(
        sender=known,
        thread=Section("used", tuple(thread)) if thread else Section("empty"),
        events=_section(records, "event"),
        tasks=_section(records, "task"),
        reminders=_section(records, "reminder"),
    )


def _moment_text(moment: datetime | date | None) -> str:
    if isinstance(moment, datetime):
        return moment.strftime(_STAMP)
    return moment.isoformat() if moment is not None else ""


def _appointment(event_start: str, event_was: str) -> SortedMail:
    """A sort that read this appointment and said nothing else: what a brief is told."""
    return SortedMail(
        nature=MailNature.ACTION,
        priority=MailPriority.NORMAL,
        summary="",
        deadline=None,
        needs=(),
        items=(),
        event_start=read_start(event_start),
        event_on=day_of(read_start(event_start)),
        event_was=read_moment(event_was),
        bill=None,
        amount_refused=False,
        copy_settled=False,
        pay_settled=False,
        start_refused=False,
    )


def render_sort(
    mail: Mapping[str, Any],
    *,
    reader_name: str,
    language: str,
    today: date,
    now: str,
    own_address: str = "",
    conversation: Sequence[str] = (),
    labels: OwnLabels = NO_LABELS,
) -> str:
    """Production's sort prompt for a corpus mail, shown the conversation it answers and the
    reader's own labels."""
    context = _sort_context(
        mail,
        reader_name=reader_name,
        language=language,
        today=today,
        now=now,
        own_address=own_address,
        conversation=conversation,
        labels=labels,
    )
    return render_sort_prompt(to_mail(mail), context)


def settle_sorted(
    answer: MailSort,
    mail: Mapping[str, Any],
    *,
    today: date,
    own_address: str = "",
    labels: OwnLabels = NO_LABELS,
) -> Kept:
    """What production keeps of a sort, as the table shows it the day the mail arrives."""
    seen = addressing(str(mail.get("to") or ""), str(mail.get("cc") or ""), own_address)
    kept = settle_sort(answer, to_mail(mail), today=today, addressing=seen, labels=labels)
    silent = kept.nature in PRODUCTION_SILENT
    priority = pressing(
        kept.nature,
        kept.priority,
        kept.deadline,
        received=today,
        today=today,
        moments=days_to_read(kept.event_on, kept.event_was),
        changed=kept.event_was is not None,
    )
    bill = kept.bill
    said = {
        "merchant": bill.merchant if bill else "",
        "subject": bill.subject if bill else "",
        "direction": bill.direction.value if bill and bill.direction else "",
        "amount": bill.amount if bill else "",
        "currency": bill.currency if bill else "",
        "recurrence": bill.recurrence.value if bill and bill.recurrence else "",
        "payment": bill.payment.value if bill and bill.payment else "",
    }
    answered_bill = any(
        getattr(answer, name) for name in MailSort.model_fields if name.startswith("bill_")
    )
    return Kept(
        nature=kept.nature.value,
        priority=priority.value,
        category=production_category(kept.nature, priority).value,
        summary=kept.summary,
        deadline=kept.deadline.isoformat() if kept.deadline else "",
        actions=() if silent else tuple(CREATION_OF_NEED[need].value for need in kept.needs),
        event_on=kept.event_on.isoformat() if kept.event_on else "",
        bill={name: value for name, value in said.items() if value},
        amount_refused=kept.amount_refused,
        bill_cleared=kept.nature is MailNature.NOISE and answered_bill,
        event_start=_moment_text(kept.event_start),
        event_was=_moment_text(kept.event_was),
        copy_settled=kept.copy_settled,
        pay_settled=kept.pay_settled,
        start_refused=kept.start_refused,
        label=kept.label.name if kept.label else "",
    )


def render_brief(
    mail: Mapping[str, Any],
    *,
    reader_name: str,
    language: str,
    today: date,
    now: str,
    sender: Mapping[str, Any] | None,
    thread: Sequence[str],
    records: Sequence[Record],
    own_address: str = "",
    event_start: str = "",
    event_was: str = "",
) -> str:
    """Production's brief prompt for a corpus mail, its records shown as the corpus lists them."""
    context = _sort_context(
        mail,
        reader_name=reader_name,
        language=language,
        today=today,
        now=now,
        own_address=own_address,
        conversation=thread,
    )
    shown = production_records(records)
    return render_brief_prompt(
        to_mail(mail),
        context,
        _appointment(event_start, event_was),
        _mail_context(sender, thread, shown),
        shown,
    )


def _written(proposal: Proposal) -> str:
    return (
        f"{proposal.kind.value}:{proposal.record.ref}" if proposal.record else proposal.kind.value
    )


def settle_brief(
    answer: MailBrief,
    records: Sequence[Record],
    *,
    language: str,
    event_start: str = "",
    event_was: str = "",
    read: str = "",
) -> Kept:
    """What production keeps of a brief: its words and the proposals on listed records
    (``read``: the prompt it was given, a mis-encoding it held being no model's own)."""
    shown = production_records(records)
    kept = production_settle_brief(
        answer, shown, _appointment(event_start, event_was), language=language, read=read
    )
    return Kept(
        summary=kept.summary,
        actions=tuple(_written(proposal) for proposal in kept.proposals),
        dropped=kept.refused,
        refs_repaired=kept.refs_repaired,
        event_start=event_start,
        event_was=event_was,
        collides=tuple(record.ref for record in kept.collides),
        language_fallback=kept.fallback is SummaryFallback.LANGUAGE,
    )


def keep_actions(
    raw: Sequence[str], records: Sequence[Record]
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The proposals production keeps of a list, and the ones it refuses (``kind[:REF]``)."""
    kept, refused = keep_proposals(raw, production_records(records))
    return tuple(_written(proposal) for proposal in kept), refused


def collisions(
    actions: Sequence[str], event_start: str, records: Sequence[Record], *, was: str = ""
) -> tuple[str, ...]:
    """The listed events production computes an appointment would overlap (by reference)."""
    shown = production_records(records)
    proposals, _ = keep_proposals(actions, shown)
    found = production_collisions(proposals, read_start(event_start), shown, was=read_moment(was))
    return tuple(record.ref for record in found)


__all__ = [
    "BODY_TOKENS",
    "CATEGORIES",
    "CREATIONS",
    "NATURES",
    "NEEDS",
    "PRIORITIES",
    "SILENT_NATURES",
    "Kept",
    "MailBrief",
    "MailSort",
    "Record",
    "collisions",
    "displayed_category",
    "keep_actions",
    "mail_text",
    "production_records",
    "render_brief",
    "render_sort",
    "same_amount",
    "settle_brief",
    "settle_sorted",
    "stated_amount",
    "to_mail",
]
