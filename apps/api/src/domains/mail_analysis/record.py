"""What the analysis said of one mail, as its row keeps it: encrypted, versioned, read leniently.

A row's PLAIN columns order and count the panel (its nature, priority and dates); its WORDS, and
what a gesture needs, rest encrypted here (``analysis_encrypted``): the summary shown, what the
mail calls for and what it brings (``items``), the money it states, the appointment it sets or
moves, what LIA proposes — each proposal with what its gesture opens (the event in its
calendar, the task in its list, the reminder) or what it creates —, the events in that
appointment's way, who the sender is to the reader, and the person's own label the mail
belongs under (``labels``).

A brief's words and proposals win over the sort's; without one, what the mail calls for becomes
the creations it proposes (``proposals.proposals_of_sort``). A record an older version wrote is
read with what it lacks at its defaults (``version`` says which wrote it); a value that is no
record of ours is no analysis — the row is analysed again —, never a crash.
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Final

import structlog
from pydantic import BaseModel, ConfigDict, Field

from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.mail_analysis.brief import BriefedMail
from src.domains.mail_analysis.items import MailItem
from src.domains.mail_analysis.labels import ChosenLabel, LabelKind
from src.domains.mail_analysis.proposals import Proposal, proposals_of_sort
from src.domains.mail_analysis.records import Record, RecordKind
from src.domains.mail_analysis.sender import MailSender, SenderKind
from src.domains.mail_analysis.sort import SortedMail
from src.domains.mail_analysis.vocabulary import (
    BillDirection,
    BillPayment,
    BillRecurrence,
    MailNeed,
    MailProposal,
)

logger = structlog.get_logger(__name__)

#: The shape a record is written in; a reader takes what an older one lacks at its defaults
#: (2: what the mail brings, the appointment's day without a time; 3: the label proposed).
RECORD_VERSION: Final = 3


class RecordedTarget(BaseModel):
    """A record of the reader's a proposal opens, or an event in the appointment's way."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    kind: RecordKind = Field(description="An event, a task or a reminder.")
    target: str = Field(default="", description="What a gesture opens: the record's id.")
    container: str = Field(default="", description="Its calendar or its task list.")
    title: str = Field(default="", description="Its title, as the brief was shown it.")
    when: str = Field(default="", description="Its time, on the reader's wall, as shown.")


class RecordedItem(BaseModel):
    """One thing the mail brings to the reader's calendar or lists (``items.MailItem``)."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    kind: MailNeed = Field(description="An appointment, something to do or to remember.")
    title: str = Field(default="", description="Its name, in the reader's language.")
    day: date | None = Field(default=None, description="Its day, when the mail gives one.")
    at: time | None = Field(default=None, description="Its time, on its day, when given.")
    place: str = Field(default="", description="Where, as the mail writes it.")
    person: str = Field(default="", description="Who it is with, as the mail names them.")

    def item(self) -> MailItem:
        """The settled item it records."""
        return MailItem(
            kind=self.kind,
            title=self.title,
            day=self.day,
            at=self.at,
            place=self.place,
            person=self.person,
        )


class RecordedProposal(BaseModel):
    """One thing LIA proposes to do now."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    kind: MailProposal = Field(description="What it is.")
    record: RecordedTarget | None = Field(
        default=None, description="The record it changes; none for a creation or a reply."
    )
    item: RecordedItem | None = Field(
        default=None, description="What a creation makes of what the mail brings, when known."
    )


class RecordedBill(BaseModel):
    """The money a mail states, as it writes it; a field it does not state is empty."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    merchant: str = Field(default="", description="Who bills or pays.")
    subject: str = Field(default="", description="What the money is for.")
    direction: BillDirection | None = Field(default=None, description="Debit or credit.")
    amount: str = Field(default="", description="The total, kept only where the mail writes it.")
    currency: str = Field(default="", description="Its ISO 4217 code.")
    recurrence: BillRecurrence | None = Field(default=None, description="How often it moves.")
    payment: BillPayment | None = Field(default=None, description="How it moves.")


class RecordedLabel(BaseModel):
    """The person's own label a mail belongs under: what the panel's gesture applies."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    kind: LabelKind = Field(description="A label put on the mail, or a folder it moves into.")
    ref: str = Field(description="What the Tools' door takes: a label's id, a folder's path.")
    name: str = Field(description="The person's own spelling.")

    def chosen(self) -> ChosenLabel:
        """The label it records."""
        return ChosenLabel(kind=self.kind, ref=self.ref, name=self.name)


class AnalysisRecord(BaseModel):
    """What the analysis said of one mail (see the module)."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    version: int = Field(default=RECORD_VERSION, description="The shape the record was written in.")
    summary: str = Field(default="", description="The words the row shows.")
    briefed: bool = Field(default=False, description="A brief read what is known around it.")
    needs: list[MailNeed] = Field(default_factory=list, description="What the mail calls for.")
    items: list[RecordedItem] = Field(
        default_factory=list, description="What it brings to the reader's calendar and lists."
    )
    proposals: list[RecordedProposal] = Field(
        default_factory=list, description="What LIA proposes, the most useful first."
    )
    bill: RecordedBill | None = Field(default=None, description="The money the mail states.")
    event_start: datetime | None = Field(
        default=None, description="The appointment's start, on the reader's wall, when timed."
    )
    event_on: date | None = Field(
        default=None, description="The appointment's day, with or without a time."
    )
    event_was_at: datetime | None = Field(
        default=None, description="Its earlier start, when the mail gives a time."
    )
    event_was_on: date | None = Field(
        default=None, description="Its earlier day, when the mail gives a day alone."
    )
    in_the_way: list[RecordedTarget] = Field(
        default_factory=list, description="The listed events the appointment would overlap."
    )
    sender: SenderKind = Field(default="unknown", description="Who the sender is to the reader.")
    sender_name: str = Field(
        default="", description="The contact's name, when the sender is or claims to be one."
    )
    label: RecordedLabel | None = Field(
        default=None,
        description="The person's own label it belongs under; none, or settled by a label put.",
    )


def _target(record: Record) -> RecordedTarget:
    return RecordedTarget(
        kind=record.kind,
        target=record.target,
        container=record.container,
        title=record.title,
        when=record.when,
    )


def _item(item: MailItem) -> RecordedItem:
    return RecordedItem(
        kind=item.kind,
        title=item.title,
        day=item.day,
        at=item.at,
        place=item.place,
        person=item.person,
    )


def _proposal(proposal: Proposal) -> RecordedProposal:
    target = _target(proposal.record) if proposal.record is not None else None
    created = _item(proposal.item) if proposal.item is not None else None
    return RecordedProposal(kind=proposal.kind, record=target, item=created)


def recorded(
    sorted_mail: SortedMail, briefed: BriefedMail | None, sender: MailSender
) -> AnalysisRecord:
    """The record of one mail's analysis: its sort, and its brief when one ran.

    Args:
        sorted_mail: The settled sort.
        briefed: The settled brief, or None.
        sender: Who the sender is to the reader.

    Returns:
        The record.
    """
    bill = sorted_mail.bill
    was = sorted_mail.event_was
    proposals = (
        briefed.proposals
        if briefed is not None
        else proposals_of_sort(sorted_mail.needs, sorted_mail.items)
    )
    return AnalysisRecord(
        summary=briefed.summary if briefed is not None else sorted_mail.summary,
        briefed=briefed is not None,
        needs=list(sorted_mail.needs),
        items=[_item(item) for item in sorted_mail.items],
        proposals=[_proposal(proposal) for proposal in proposals],
        bill=(
            RecordedBill(
                merchant=bill.merchant,
                subject=bill.subject,
                direction=bill.direction,
                amount=bill.amount,
                currency=bill.currency,
                recurrence=bill.recurrence,
                payment=bill.payment,
            )
            if bill is not None
            else None
        ),
        event_start=sorted_mail.event_start,
        event_on=sorted_mail.event_on,
        event_was_at=was if isinstance(was, datetime) else None,
        event_was_on=was if isinstance(was, date) and not isinstance(was, datetime) else None,
        in_the_way=[_target(record) for record in briefed.collides] if briefed else [],
        sender=sender.kind,
        sender_name=sender.name,
        label=(
            RecordedLabel(kind=chosen.kind, ref=chosen.ref, name=chosen.name)
            if (chosen := sorted_mail.label) is not None
            else None
        ),
    )


def seal_record(record: AnalysisRecord) -> str:
    """The record, encrypted for its row."""
    return encrypt_data(record.model_dump_json())


def open_record(sealed: str) -> AnalysisRecord | None:
    """The record a row holds, or None when it holds none this version can read."""
    try:
        return AnalysisRecord.model_validate_json(decrypt_data(sealed))
    except ValueError as failure:  # an undecryptable value, or no record (a ValidationError)
        # Facts only (ADR-317): the record may quote the mail.
        logger.warning("mail_analysis_record_unreadable", error_type=type(failure).__name__)
        return None


__all__ = [
    "RECORD_VERSION",
    "AnalysisRecord",
    "RecordedBill",
    "RecordedItem",
    "RecordedLabel",
    "RecordedProposal",
    "RecordedTarget",
    "open_record",
    "recorded",
    "seal_record",
]
