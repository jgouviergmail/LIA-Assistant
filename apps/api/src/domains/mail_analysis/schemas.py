"""The inbox analysis' API vocabulary: the panel's state and rows, and what a person changes.

A row tells what the analysis said of one mail AT THIS READING: its category is the person's
correction, else the one derived from the mail's nature and how much it presses today
(``rules.pressing``) — never the judgement frozen when the mail arrived. Words (who wrote, the
subject, the summary, the money, the records a gesture opens) come decrypted for the rows of
the page alone; the counts come from every visible row, exact (ADR-185). Nothing here is a
translated sentence: the screen words every state from its own keys.
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from src.core.constants import MAIL_ANALYSIS_PANEL_PAGE_MAX
from src.domains.mail_analysis.labels import LabelKind
from src.domains.mail_analysis.records import RecordKind
from src.domains.mail_analysis.sender import SenderKind
from src.domains.mail_analysis.vocabulary import (
    BillDirection,
    BillPayment,
    BillRecurrence,
    MailAnalysisStatus,
    MailCategory,
    MailNature,
    MailNeed,
    MailPriority,
    MailProposal,
)

#: Whether the person's mailbox could be opened for the panel.
MailboxState = Literal["connected", "none", "unavailable"]


class MailRecordTarget(BaseModel):
    """A record of the reader's a gesture opens, or an event in an appointment's way."""

    kind: RecordKind = Field(description="An event, a task or a reminder.")
    target: str = Field(description="What a gesture opens: the record's provider id.")
    container: str = Field(description="Its calendar or its task list; empty for a reminder.")
    title: str = Field(description="Its title, as the brief was shown it.")
    when: str = Field(description="Its time on the reader's wall, as shown.")


class MailItemOut(BaseModel):
    """One thing a mail brings to the reader's calendar or lists, as a creation prefills it."""

    kind: MailNeed = Field(description="An appointment, something to do or to remember.")
    title: str = Field(description="Its name, in the reader's language.")
    day: date | None = Field(description="Its day, when the mail gives one.")
    at: time | None = Field(description="Its time on the reader's wall, on its day, when given.")
    place: str = Field(description="Where, as the mail writes it; empty when it names none.")
    person: str = Field(description="Who it is with, as the mail names them; empty when none.")


class MailProposalOut(BaseModel):
    """One thing LIA proposes to do now."""

    kind: MailProposal = Field(description="What it is.")
    record: MailRecordTarget | None = Field(
        default=None, description="The record it changes; none for a creation or a reply."
    )
    item: MailItemOut | None = Field(
        default=None, description="What a creation makes of what the mail brings, when known."
    )


class MailBillOut(BaseModel):
    """The money a mail states, as it writes it; a field it does not state is empty."""

    merchant: str = Field(description="Who bills or pays.")
    subject: str = Field(description="What the money is for.")
    direction: BillDirection | None = Field(description="Debit or credit.")
    amount: str = Field(description="The total, kept only where the mail writes it.")
    currency: str = Field(description="Its ISO 4217 code.")
    recurrence: BillRecurrence | None = Field(description="How often it moves.")
    payment: BillPayment | None = Field(description="How it moves.")


class MailLabelOut(BaseModel):
    """The person's own label a mail belongs under: what the panel offers to apply."""

    kind: LabelKind = Field(description="label (Gmail: put on the mail) or folder (moved into).")
    ref: str = Field(description="What the Tools' door takes: a label's id, a folder's path.")
    name: str = Field(description="The person's own spelling, as the gesture names it.")


class MailAnalysisRowOut(BaseModel):
    """One mail of the inbox, as the panel shows it at this reading."""

    id: UUID = Field(description="The row.")
    message_id: str = Field(description="The mail's provider id: what « open » opens.")
    thread_id: str | None = Field(description="Its conversation, when the provider names one.")
    received_at: datetime = Field(description="When it arrived.")
    sender_name: str = Field(description="The sender's display name, empty when none was sent.")
    sender_address: str = Field(description="The sender's address.")
    subject: str = Field(description="The subject.")
    status: MailAnalysisStatus = Field(
        description="pending (being sorted), sorted (being briefed), ready or failed."
    )
    category: MailCategory | None = Field(
        description="The person's correction, else the analysis' at this reading; none yet."
    )
    corrected: bool = Field(description="The category is the person's own.")
    nature: MailNature | None = Field(description="What the analysis said the mail is.")
    priority: MailPriority | None = Field(description="How much it presses at this reading.")
    deadline_on: date | None = Field(description="The date it asks something by.")
    event_start: datetime | None = Field(
        description="The appointment it sets or moves, on the reader's wall."
    )
    event_on: date | None = Field(
        description="The appointment's day, with or without a time (a plain column, sorted on)."
    )
    event_was_at: datetime | None = Field(description="Its earlier start, when a time is said.")
    event_was_on: date | None = Field(description="Its earlier day, when a day alone is said.")
    summary: str = Field(description="The words the row shows.")
    briefed: bool = Field(description="A brief read what is known around the mail.")
    needs: list[MailNeed] = Field(description="What the mail calls for.")
    items: list[MailItemOut] = Field(
        description="What it brings to the reader's calendar and lists, whatever its category."
    )
    proposals: list[MailProposalOut] = Field(
        description="What LIA proposes, the most useful first."
    )
    bill: MailBillOut | None = Field(description="The money the mail states.")
    in_the_way: list[MailRecordTarget] = Field(
        description="The listed events the appointment would overlap (computed)."
    )
    sender_kind: SenderKind = Field(description="Who the sender is to the reader.")
    sender_contact_name: str = Field(
        description="The contact's name, when the sender is or claims to be one."
    )
    answered_at: datetime | None = Field(
        description="When the person answered it; the row stays until the end of that day."
    )
    error_code: str | None = Field(description="Why the last step did not end, as a code.")
    label: MailLabelOut | None = Field(
        default=None,
        description="The person's own label it belongs under, the panel's gesture; none.",
    )


class MailAnalysisCounts(BaseModel):
    """What every visible row amounts to, exact: each row in one part, the parts adding up
    to the total."""

    by_category: dict[MailCategory, int] = Field(
        description="Rows per category, the person's included, every one."
    )
    pending: int = Field(description="Rows with no category yet, being analysed.")
    failed: int = Field(description="Rows with no category, whose analysis failed.")
    unjudged: int = Field(
        description="Rows with nothing to judge: answered before their analysis was asked."
    )
    total: int = Field(description="Every visible row.")


class MailAnalysisReadState(BaseModel):
    """Where the read of the mailbox stands."""

    synced_at: datetime | None = Field(description="When a read last succeeded.")
    requested_at: datetime | None = Field(description="When a read was last asked for.")
    failures: int = Field(description="Reads failed in a row since the last success.")
    error_code: str | None = Field(description="Why the last read failed, as a code.")
    more_to_read: bool = Field(description="The last read left new mails for the next one.")


class MailAnalysisToday(BaseModel):
    """What the person's analysis did since their day began, and what it cost them."""

    mails: int = Field(description="Mails analysed today, whatever became of their rows.")
    cost_eur: float = Field(description="What their sorts and briefs were billed today, in euros.")


class MailAnalysisMark(BaseModel):
    """One listed mail, as the panel shows it."""

    message_id: str = Field(description="The listed mail's id in the mailbox read now.")
    category: MailCategory | None = Field(
        description="Its category at this reading — the person's, else the analysis'; None "
        "while it is being analysed, or when its analysis failed or judged nothing."
    )


class MailAnalysisMarks(BaseModel):
    """What the analysis says of the mails a list shows (the list's sort chip reads it)."""

    covers: bool = Field(
        description="The analysis is on and reads the mailbox read now: its categories are "
        "authoritative for the list. False: the list is weighed as it was before it."
    )
    items: list[MailAnalysisMark] = Field(
        description="The listed mails the analysis holds; a mail it does not hold is absent."
    )


class MailAnalysisPanel(BaseModel):
    """Everything the panel shows, in one read."""

    available: bool = Field(description="The instance offers the analysis (ceiling and switch).")
    enabled: bool = Field(description="The person turned it on.")
    since_on: date | None = Field(description="The first day it covers.")
    whole_inbox: bool = Field(description="The person asked for the whole inbox.")
    attachment_text_enabled: bool = Field(
        description="The beginning of a mail's first document is read with it."
    )
    paused: bool = Field(description="A spending ceiling refuses the person's next model call.")
    stopped: bool = Field(
        description="The person stopped the analysis: mails wait until they resume it."
    )
    mailbox: MailboxState = Field(description="Whether the mailbox could be opened.")
    read: MailAnalysisReadState = Field(description="Where the read of the mailbox stands.")
    today: MailAnalysisToday = Field(description="What the analysis did and cost today.")
    under_way: int = Field(
        description="Shown rows whose analysis is under way: a first one, or another one asked."
    )
    counts: MailAnalysisCounts = Field(description="Every visible row, counted.")
    rows: list[MailAnalysisRowOut] = Field(description="The page, the most pressing first.")
    matching: int = Field(description="The rows the page was cut from (its filter applied).")
    limit: int = Field(description="The page's size.")
    offset: int = Field(description="Rows skipped before the page.")
    tracked_max: int = Field(description="The newest mails of the inbox the analysis covers.")


class MailAnalysisSettingsOut(BaseModel):
    """The person's own switches of their analysis, as the settings show them (L10c).

    The same switches as the panel's dialog — one form behind two doors —, read without
    opening the mailbox: the settings need no row of it.
    """

    available: bool = Field(description="The instance offers the analysis (ceiling and switch).")
    enabled: bool = Field(description="The person turned it on; never asked is off.")
    attachment_text_enabled: bool = Field(
        description="The beginning of a mail's first document is read with it."
    )


class MailAnalysisSettingsUpdate(BaseModel):
    """What a person changes of their analysis; a field left out is kept."""

    enabled: bool | None = Field(default=None, description="Turn the analysis on or off.")
    attachment_text_enabled: bool | None = Field(
        default=None, description="Read the beginning of a mail's first document with it."
    )


class MailAnalysisSelection(BaseModel):
    """The rows of the panel one act is asked for: a row's gesture, or a section's."""

    row_ids: list[UUID] = Field(
        min_length=1,
        max_length=MAIL_ANALYSIS_PANEL_PAGE_MAX,
        description="The rows, as the panel lists them; at most a page.",
    )


class MailAnalysisActed(BaseModel):
    """What an act on a selection did."""

    row_ids: list[UUID] = Field(
        description="The rows it was done on: the person's own among those asked, once each."
    )


class MailAnalysisCorrection(BaseModel):
    """The category a person gives a mail, and whether it holds for its sender."""

    category: MailCategory = Field(description="The category the person gives it.")
    remember: bool = Field(
        default=False,
        description="Give every mail of this sender the same category, now and to come.",
    )


class MailAnalysisRuleOut(BaseModel):
    """A category a person gave a sender."""

    id: UUID = Field(description="The rule.")
    sender_address: str = Field(description="The sender's address.")
    category: MailCategory = Field(description="The category every mail of theirs takes.")
    created_at: datetime = Field(description="When it was given.")


class MailAnalysisWholeInboxAsk(BaseModel):
    """How much of the inbox a person asks analysed."""

    again: bool = Field(
        default=False,
        description="Analyse again every mail analysed already, beside those not analysed yet.",
    )


class MailAnalysisWholeInbox(BaseModel):
    """What analysing the whole inbox would take, before the person asks for it."""

    mails: int = Field(description="Mails of the inbox the rows do not know yet, newest first.")
    complete: bool = Field(description="False when the covered bound cut the inbox's listing.")
    cost_eur: float | None = Field(
        description=(
            "What analysing them would cost, in euros, at what an analysed mail cost lately; "
            "none when nothing was billed yet to price it on."
        )
    )
    analysed: int = Field(
        description="Mails analysed already that a complete re-analysis would sort again."
    )
    again_cost_eur: float | None = Field(
        description="What analysing everything again would cost, in euros, at the same price."
    )
    tracked_max: int = Field(description="The newest mails of the inbox the analysis covers.")


__all__ = [
    "MailAnalysisCorrection",
    "MailAnalysisCounts",
    "MailAnalysisPanel",
    "MailAnalysisReadState",
    "MailAnalysisRowOut",
    "MailAnalysisRuleOut",
    "MailAnalysisSettingsUpdate",
    "MailAnalysisToday",
    "MailAnalysisWholeInbox",
    "MailAnalysisWholeInboxAsk",
    "MailBillOut",
    "MailProposalOut",
    "MailRecordTarget",
    "MailboxState",
]
