"""The sort: one short structured call that reads ONE mail and qualifies it.

A model answers two axes — what the mail is to its reader, how much it presses — a summary in
the reader's language, whether an answer is expected, what the mail BRINGS to the reader's
calendar and lists whatever its category (``items``: an appointment with or without a time,
something to do, something to remember), the appointment it moves, and the money it states.
It reads the mail with the earlier messages of its conversation, when there are some: « OK for
Thursday » says which Thursday only with what it answers (the bench,
``apps/api/scripts/mail_analysis``, fifth round). It is told nothing of the sender: that line
changed no category (third round). The schema SENT is fixed-shape (``OutputSchema``: every
field required, nothing optional left to count against a provider's grammar); the answer is
READ leniently — a missing key is its default, a word off a closed vocabulary is read on the
VISIBLE side (an unknown nature shows the mail, it never hides it), every size is trimmed — and
settled by the rules no model enforces (:func:`settle_sort`, ``rules``, ``items``). One answer
is refused whole: words the model wrote mis-encoded, which no person can read
(:class:`GarbledAnswerError`, the row's sort is tried again). The prompt is the store's
(``mail_analysis_sort``): its rules above the marker; the conversation, the mail and the facts
the code computed below, the conversation and the mail as external content.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum
from typing import Final
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.runnables import RunnableConfig
from pydantic import Field, field_validator

from src.core.constants import (
    MAIL_ANALYSIS_BILL_FIELD_MAX_CHARS,
    MAIL_ANALYSIS_ITEMS_MAX,
    MAIL_ANALYSIS_SORT_LLM_TYPE,
    MAIL_ANALYSIS_SUMMARY_MAX_CHARS,
    MAIL_ANALYSIS_URGENT_DAYS,
)
from src.core.i18n import get_language_name
from src.core.llm_config_helper import short_answer_config
from src.core.prompt_layout import single_call_messages
from src.core.prompt_store import read_prompt_file
from src.domains.mail_analysis.items import MailItem, MailSortItem, appointment, settle_items
from src.domains.mail_analysis.labels import NO_LABELS, ChosenLabel, OwnLabels
from src.domains.mail_analysis.mail_block import (
    MailForModel,
    addressed_words,
    clock,
    conversation_block,
    lines,
    mail_block,
    mail_text,
)
from src.domains.mail_analysis.rules import (
    SILENT_NATURES,
    Addressing,
    invents_misencoding,
    possible_moments,
    read_deadline,
    read_moment,
    stated_amount,
    trim_words,
)
from src.domains.mail_analysis.sources import Section
from src.domains.mail_analysis.vocabulary import (
    BillDirection,
    BillPayment,
    BillRecurrence,
    MailNature,
    MailNeed,
    MailPriority,
)
from src.infrastructure.llm import get_llm
from src.infrastructure.llm.output_schema import OutputSchema
from src.infrastructure.llm.structured_output import get_structured_output

#: The sort's prompt in the store.
SORT_PROMPT: Final = "mail_analysis_sort"
#: The node its spend and its traces are filed under.
SORT_NODE: Final = "mail_analysis_sort"
#: The informal pronoun the application says to its reader, per language: it travels WITH the
#: language of one call (a list of them in the rules made one family write French to an
#: English reader, measured 2026-11-23).
READER_PRONOUN: Final[dict[str, str]] = {
    "fr": "tu",
    "en": "you",
    "de": "du",
    "es": "tú",
    "it": "tu",
    "zh-CN": "你",
}
#: What a lenient reading takes for « yes » when a model writes a word for a boolean.
_YES: Final = frozenset({"true", "yes", "1"})


class GarbledAnswerError(ValueError):
    """The model wrote words mis-encoded that it did not read so: nothing it said is kept."""


def _closed(value: str, vocabulary: type[StrEnum], default: str) -> str:
    """A word of ``vocabulary``, whatever its case and spaces; else ``default``."""
    normalised = value.strip().lower()
    return normalised if normalised in {member.value for member in vocabulary} else default


class MailSort(OutputSchema):
    """What the sort answers of one mail: words CLOSED, sizes TRIMMED, never refused."""

    nature: str = Field(
        default=MailNature.INFORMATION.value,
        description=" | ".join(member.value for member in MailNature),
    )
    priority: str = Field(
        default=MailPriority.NORMAL.value,
        description=" | ".join(member.value for member in MailPriority),
    )
    summary: str = Field(default="", description="Plain sentences in the reader's language.")
    deadline: str = Field(default="", description="YYYY-MM-DD, or empty.")
    reply: bool = Field(default=False, description="true when the sender expects an answer.")
    items: list[MailSortItem] = Field(
        default_factory=list,
        description="What the e-mail brings to the reader's calendar or lists; empty when none.",
    )
    event_was: str = Field(default="", description="YYYY-MM-DD HH:MM or YYYY-MM-DD, or empty.")
    bill_merchant: str = Field(default="", description="Who bills or pays, as written.")
    bill_subject: str = Field(default="", description="What the money is for, a few words.")
    bill_direction: str = Field(default="", description="debit | credit, or empty.")
    bill_amount: str = Field(default="", description="The total, digits as written, or empty.")
    bill_currency: str = Field(default="", description="ISO 4217 code, or empty.")
    bill_recurrence: str = Field(
        default="",
        description=" | ".join(member.value for member in BillRecurrence) + ", or empty.",
    )
    bill_payment: str = Field(
        default="",
        description=" | ".join(member.value for member in BillPayment) + ", or empty.",
    )
    label: str = Field(
        default="",
        description="One of the reader's labels listed below, written as listed, or empty.",
    )

    @field_validator("nature", mode="after")
    @classmethod
    def _closed_nature(cls, value: str) -> str:
        # The visible side: an unreadable nature shows the mail, it never hides it.
        return _closed(value, MailNature, MailNature.INFORMATION.value)

    @field_validator("priority", mode="after")
    @classmethod
    def _closed_priority(cls, value: str) -> str:
        return _closed(value, MailPriority, MailPriority.NORMAL.value)

    @field_validator("summary", mode="after")
    @classmethod
    def _bounded_summary(cls, value: str) -> str:
        return trim_words(value, MAIL_ANALYSIS_SUMMARY_MAX_CHARS)

    @field_validator("reply", mode="before")
    @classmethod
    def _lenient_reply(cls, value: object) -> bool:
        return value if isinstance(value, bool) else str(value).strip().lower() in _YES

    @field_validator("items", mode="before")
    @classmethod
    def _objects_only(cls, value: object) -> list[object]:
        # A list of objects or nothing: a word, or an entry that is no object, is no item.
        if not isinstance(value, list):
            return []
        return [item for item in value if isinstance(item, dict | MailSortItem)]

    @field_validator("bill_direction", mode="after")
    @classmethod
    def _closed_direction(cls, value: str) -> str:
        return _closed(value, BillDirection, "")

    @field_validator("bill_recurrence", mode="after")
    @classmethod
    def _closed_recurrence(cls, value: str) -> str:
        return _closed(value, BillRecurrence, "")

    @field_validator("bill_payment", mode="after")
    @classmethod
    def _closed_payment(cls, value: str) -> str:
        return _closed(value, BillPayment, "")

    @field_validator("bill_merchant", "bill_subject", "bill_amount", mode="after")
    @classmethod
    def _one_line(cls, value: str) -> str:
        return trim_words(value, MAIL_ANALYSIS_BILL_FIELD_MAX_CHARS)

    @field_validator("bill_currency", mode="after")
    @classmethod
    def _currency_code(cls, value: str) -> str:
        code = value.strip().upper()
        return code if len(code) == 3 and code.isalpha() else ""


@dataclass(frozen=True, slots=True)
class Bill:
    """The money a mail states, as it writes it; a field it does not state is None or ""."""

    merchant: str
    subject: str
    direction: BillDirection | None
    amount: str
    currency: str
    recurrence: BillRecurrence | None
    payment: BillPayment | None


@dataclass(frozen=True, slots=True)
class SortedMail:
    """What is kept of a sort, once the rules no model enforces are applied.

    Attributes:
        nature: What the mail is to its reader.
        priority: How much it pressed when it arrived — how much it presses on the day it is
            READ is ``rules.pressing``'s, at every reading.
        summary: The words shown on the row.
        deadline: The date the reader must act by, or None.
        needs: What the mail calls for — an answer, then the kinds of what it brings, once
            each (none for billing and noise).
        items: What it brings to the reader's calendar and lists (none for billing and noise).
        event_start: The start of the appointment it sets or moves, on the reader's wall, when
            the mail gives a time.
        event_on: That appointment's day, with or without a time (``items.appointment``).
        event_was: Its earlier start, or its day alone, when the mail moves or cancels it.
        bill: The money it states, the amount kept only when the mail writes it.
        amount_refused: The model answered an amount the mail does not write.
        copy_settled: An « action » answered for a reader only in copy, of whom the mail calls
            for nothing, was read as information.
        pay_settled: A « billing » answered for money the reader must pay by hand was read as
            an action.
        start_refused: A day, or an earlier start, that cannot be was refused.
        label: The person's own label it belongs under, when the model named one of theirs
            the mail does not wear yet (``labels.OwnLabels.chosen``); None otherwise.
    """

    nature: MailNature
    priority: MailPriority
    summary: str
    deadline: date | None
    needs: tuple[MailNeed, ...]
    items: tuple[MailItem, ...]
    event_start: datetime | None
    event_on: date | None
    event_was: datetime | date | None
    bill: Bill | None
    amount_refused: bool
    copy_settled: bool
    pay_settled: bool
    start_refused: bool
    label: ChosenLabel | None = None


@dataclass(frozen=True, slots=True)
class SortContext:
    """What the sort's prompt says around the mail: the facts the code knows.

    Attributes:
        reader_name: Who reads the table ("" when the account names nobody).
        language: Their language, a backend code (``normalize_language``).
        today: The current date on their wall.
        now: The current instant on their wall, in words.
        addressing: How the mail was addressed to them, computed.
        conversation: The earlier messages of its conversation, one line each, oldest first
            (``context.read_conversation``): what a reply answers. When it holds none, or could
            not be read, the mail is read alone.
        labels: The person's own labels or folders, read once per run; none, nothing is
            proposed and the prompt lists none.
        applied: The references of the labels the mail already wears.
    """

    reader_name: str
    language: str
    today: date
    now: str
    addressing: Addressing
    conversation: Section[str]
    labels: OwnLabels = NO_LABELS
    applied: frozenset[str] = frozenset()


def _conversation(conversation: Section[str]) -> str:
    """What the sort is told of the conversation before the mail: its lines, or nothing.

    Nothing is said of a conversation that was not read, or holds nothing before the mail: the
    mail is read alone, as it always was (one instruction per context, ADR-284).
    """
    if conversation.status != "used":
        return ""
    return f"{lines()['sort_conversation']}\n{conversation_block(conversation)}\n\n"


def _labels(labels: OwnLabels) -> str:
    """What the sort is told of the reader's labels: their list, or nothing (ADR-284)."""
    if not labels.entries:
        return ""
    listed = "\n".join(f"- {name}" for name in labels.names())
    cut = (
        f"{lines()['sort_labels_cut'].format(left_out=labels.left_out)}\n"
        if labels.left_out
        else ""
    )
    return f"{lines()['sort_labels']}\n{listed}\n{cut}"


def render_sort_prompt(mail: MailForModel, context: SortContext) -> str:
    """The sort's prompt for one mail, its rules above the marker.

    Args:
        mail: The mail.
        context: What the code knows around it.

    Returns:
        The rendered prompt.
    """
    told = clock(context.today, context.now)
    return read_prompt_file(SORT_PROMPT).format(
        urgent_days=MAIL_ANALYSIS_URGENT_DAYS,
        summary_max_chars=MAIL_ANALYSIS_SUMMARY_MAX_CHARS,
        items_max=MAIL_ANALYSIS_ITEMS_MAX,
        now=told["now"],
        days=told["days"],
        urgent_until=told["urgent_until"],
        reader_name=context.reader_name or lines()["reader_unnamed"],
        addressed=addressed_words(context.addressing),
        language_name=get_language_name(context.language),
        you=READER_PRONOUN[context.language],
        labels=_labels(context.labels),
        conversation=_conversation(context.conversation),
        mail=mail_block(mail),
    )


def _bill(answer: MailSort, mail: MailForModel) -> tuple[Bill | None, bool]:
    """The money the answer states, the amount kept only when the mail writes it."""
    amount = stated_amount(answer.bill_amount, mail_text(mail))
    bill = Bill(
        merchant=answer.bill_merchant,
        subject=answer.bill_subject,
        direction=BillDirection(answer.bill_direction) if answer.bill_direction else None,
        amount=amount,
        currency=answer.bill_currency,
        recurrence=BillRecurrence(answer.bill_recurrence) if answer.bill_recurrence else None,
        payment=BillPayment(answer.bill_payment) if answer.bill_payment else None,
    )
    stated = any(
        (
            bill.merchant,
            bill.subject,
            bill.direction,
            bill.amount,
            bill.currency,
            bill.recurrence,
            bill.payment,
        )
    )
    return (bill if stated else None), bool(answer.bill_amount) and not amount


def _shown_words(answer: MailSort) -> list[str]:
    """Every word of an answer a person reads."""
    words = [answer.summary, answer.bill_merchant, answer.bill_subject]
    return words + [part for item in answer.items for part in (item.title, item.place, item.person)]


def _needs(reply: bool, items: Sequence[MailItem]) -> tuple[MailNeed, ...]:
    """What a mail calls for: an answer when one is expected, then what it brings, once each."""
    kinds = ([MailNeed.REPLY] if reply else []) + [item.kind for item in items]
    return tuple(dict.fromkeys(kinds))


def _kept_nature(
    answer: MailSort, addressing: Addressing, *, asked: bool
) -> tuple[MailNature, bool, bool]:
    """The nature kept, and which rule settled it (see :func:`settle_sort`).

    Returns:
        ``(nature, copy_settled, pay_settled)``.
    """
    nature = MailNature(answer.nature)
    copy_settled = nature is MailNature.ACTION and not asked and addressing.in_copy
    if copy_settled:
        nature = MailNature.INFORMATION
    pay_settled = nature is MailNature.BILLING and answer.bill_payment == BillPayment.BY_HAND
    if pay_settled:
        nature = MailNature.ACTION
    return nature, copy_settled, pay_settled


def _dated(items: Sequence[MailItem]) -> tuple[datetime | None, date | None]:
    """The appointment a mail sets or moves: its start when it gives a time, and its day."""
    dated = appointment(items)
    if dated is None or dated.day is None:
        return None, None
    start = datetime.combine(dated.day, dated.at) if dated.at is not None else None
    return start, dated.day


def settle_sort(
    answer: MailSort,
    mail: MailForModel,
    *,
    today: date,
    addressing: Addressing,
    labels: OwnLabels = NO_LABELS,
    applied: Collection[str] = (),
) -> SortedMail:
    """What is kept of a sort (see the module).

    - Words the model wrote mis-encoded, that the mail does not hold so, are no answer.
    - A reader only in copy, of whom the mail calls for nothing — no answer, nothing it
      brings —, was asked nothing: an « action » the model answered so is information.
    - HOW the money moves decides upward: a bill to pay by hand is an action, whatever it was
      called.
    - Noise carries no bill, no deadline, no appointment and nothing it calls for; billing calls
      for nothing and brings nothing.
    - What a mail brings is settled by ``items``: its first dated event is the appointment it
      sets or moves; a day that cannot be is refused, and so is an earlier start
      (``rules.possible_moments``).
    - A label is one of the person's own the mail does not wear yet, or none: a model never
      names a label into being (``labels.OwnLabels.chosen``).

    Args:
        answer: The model's validated answer.
        mail: The mail it qualified.
        today: The day it arrives, on the reader's wall.
        addressing: How it was addressed, computed.
        labels: The person's own labels the sort was shown.
        applied: The references of the labels the mail already wears.

    Returns:
        The sort as a row keeps it.

    Raises:
        GarbledAnswerError: The answer's words are mis-encoded where the mail's are not.
    """
    if invents_misencoding(_shown_words(answer), "\n".join((mail.sender, mail_text(mail)))):
        raise GarbledAnswerError(SORT_NODE)
    items, day_refused = settle_items(answer.items, today)
    nature, copy_settled, pay_settled = _kept_nature(
        answer, addressing, asked=answer.reply or bool(items)
    )
    bill, amount_refused = _bill(answer, mail)
    noise = nature is MailNature.NOISE
    silent = nature in SILENT_NATURES
    brought = () if silent else items
    start, day = _dated(brought)
    was = read_moment(answer.event_was)
    _, kept_was = possible_moments(start, was, today)
    return SortedMail(
        nature=nature,
        priority=MailPriority.NORMAL if noise else MailPriority(answer.priority),
        summary=answer.summary,
        deadline=None if noise else read_deadline(answer.deadline),
        needs=() if silent else _needs(answer.reply, brought),
        items=brought,
        event_start=start,
        event_on=day,
        event_was=None if silent else kept_was,
        bill=None if noise else bill,
        amount_refused=amount_refused and not noise,
        copy_settled=copy_settled,
        pay_settled=pay_settled,
        start_refused=day_refused or kept_was != was,
        label=labels.chosen(answer.label, applied=applied),
    )


async def sort_mail(
    mail: MailForModel, context: SortContext, *, user_id: UUID, tokens: BaseCallbackHandler
) -> SortedMail:
    """Ask the sort's slot about one mail, as a short answer, and settle what it said.

    The tokens are recorded by the caller's ``tokens`` handler — the run's accounting, which
    bills them to the person (``LLM_SPEND_ROADS``: CALLER, the runner's ``out_of_turn_spend``),
    every attempt included; both ceilings are asked at the door (``get_structured_output``),
    which raises ``UsageLimitExceededError`` past one.

    Args:
        mail: The mail.
        context: What the code knows around it.
        user_id: The person whose mail it is.
        tokens: What records the call's tokens: the run's ``TokenTrackingCallback`` (a bench
            passes a ``TokenCaptureHandler``).

    Returns:
        The settled sort.

    Raises:
        UsageLimitExceededError: A spending ceiling refused the call: nothing was asked.
        StructuredOutputError: The model gave no answer the schema reads.
        GarbledAnswerError: It answered words mis-encoded (see :func:`settle_sort`).
    """
    config = short_answer_config(MAIL_ANALYSIS_SORT_LLM_TYPE)
    llm = get_llm(MAIL_ANALYSIS_SORT_LLM_TYPE, config_override=config)
    answer = await get_structured_output(
        llm,
        single_call_messages(render_sort_prompt(mail, context)),
        MailSort,
        config.provider,
        node_name=SORT_NODE,
        user_id=user_id,
        config=RunnableConfig(callbacks=[tokens]),
    )
    return settle_sort(
        answer,
        mail,
        today=context.today,
        addressing=context.addressing,
        labels=context.labels,
        applied=context.applied,
    )


__all__ = [
    "READER_PRONOUN",
    "SORT_NODE",
    "SORT_PROMPT",
    "Bill",
    "GarbledAnswerError",
    "MailSort",
    "SortContext",
    "SortedMail",
    "render_sort_prompt",
    "settle_sort",
    "sort_mail",
]
