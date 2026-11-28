"""The brief: the second call, for a mail worth reading about which something is known.

It reads the mail with what is known of its sender, its conversation and the reader's records
(``context``) and what the sort read it brings (``items``), and answers a summary that says
what the mail changes for what the reader already has, and what is useful to do now
(``MailProposal``). It answers NO time: the appointment's start is the sort's, read from the
mail and what it answers, and what it runs into is computed and marked (``appointment``,
``brief_block``). The conversation it reads is the one read before the sort, never read twice. The
schema SENT is fixed-shape (``OutputSchema``), the answer READ leniently, then settled by what no
model enforces (:func:`settle_brief`): a proposal on a listed record of its kind only, a
creation carrying what it creates, none on an event in the way of the one moved, no reference on
screen, and the sort's summary when the brief's is empty, in another language than the
reader's, or mis-encoded where nothing it read was (``SummaryFallback``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.runnables import RunnableConfig
from pydantic import Field, field_validator

from src.core.constants import (
    MAIL_ANALYSIS_ACTIONS_MAX,
    MAIL_ANALYSIS_BRIEF_LLM_TYPE,
    MAIL_ANALYSIS_BRIEF_MAX_CHARS,
)
from src.core.i18n import get_language_name
from src.core.llm_config_helper import short_answer_config
from src.core.prompt_layout import single_call_messages
from src.core.prompt_store import read_prompt_file
from src.domains.mail_analysis.appointment import collisions, moved_event, overlapping
from src.domains.mail_analysis.brief_block import (
    appointment_line,
    items_block,
    records_block,
    sender_block,
    shown_records,
    thread_block,
)
from src.domains.mail_analysis.context import MailContext
from src.domains.mail_analysis.mail_block import (
    MailForModel,
    addressed_words,
    clock,
    lines,
    mail_block,
)
from src.domains.mail_analysis.proposals import Proposal, keep_proposals, without_refs
from src.domains.mail_analysis.records import Record
from src.domains.mail_analysis.rules import (
    days_to_read,
    invents_misencoding,
    reads_as,
    trim_words,
)
from src.domains.mail_analysis.sort import READER_PRONOUN, SortContext, SortedMail
from src.domains.mail_analysis.vocabulary import SummaryFallback
from src.infrastructure.llm import get_llm
from src.infrastructure.llm.output_schema import OutputSchema
from src.infrastructure.llm.structured_output import get_structured_output

#: The brief's prompt in the store.
BRIEF_PROMPT: Final = "mail_analysis_brief"
#: The node its spend and its traces are filed under.
BRIEF_NODE: Final = "mail_analysis_brief"


class MailBrief(OutputSchema):
    """What the brief answers of one mail: its words bounded, its proposals as written."""

    summary: str = Field(default="", description="Plain sentences in the reader's language.")
    actions: list[str] = Field(
        default_factory=list,
        description="Each `kind` or `kind:REF`, the most useful first; empty when none.",
    )

    @field_validator("summary", mode="after")
    @classmethod
    def _bounded_summary(cls, value: str) -> str:
        return trim_words(value, MAIL_ANALYSIS_BRIEF_MAX_CHARS)

    @field_validator("actions", mode="after")
    @classmethod
    def _written_actions(cls, value: list[str]) -> list[str]:
        written = [item.strip() for item in value]
        return [item for index, item in enumerate(written) if item and item not in written[:index]]


@dataclass(frozen=True, slots=True)
class BriefedMail:
    """What is kept of a brief, once the rules no model enforces are applied.

    Attributes:
        summary: The words shown on the row.
        proposals: The proposals kept, the most useful first.
        refused: The proposals refused, as the model wrote them.
        refs_repaired: The references taken out of the summary.
        collides: The listed events a proposed calendar change would overlap, COMPUTED.
        fallback: Why the sort's summary stands instead of the brief's, or None.
    """

    summary: str
    proposals: tuple[Proposal, ...]
    refused: tuple[str, ...]
    refs_repaired: int
    collides: tuple[Record, ...]
    fallback: SummaryFallback | None


def render_brief_prompt(
    mail: MailForModel,
    context: SortContext,
    sorted_mail: SortedMail,
    known: MailContext,
    records: tuple[Record, ...] | None = None,
) -> str:
    """The brief's prompt for one mail, its rules above the marker.

    Args:
        mail: The mail.
        context: What the code knows of the reader around it.
        sorted_mail: The mail's sort (the appointment it sets or moves).
        known: What was read around it.
        records: The records shown, when already chosen (:func:`shown_records`).

    Returns:
        The rendered prompt.
    """
    shown = records if records is not None else shown_records(known, sorted_mail)
    marked = overlapping(sorted_mail.event_start, shown, was=sorted_mail.event_was)
    days_read = bool(days_to_read(sorted_mail.event_on, sorted_mail.event_was))
    told = clock(context.today, context.now)
    return read_prompt_file(BRIEF_PROMPT).format(
        brief_max_chars=MAIL_ANALYSIS_BRIEF_MAX_CHARS,
        actions_max=MAIL_ANALYSIS_ACTIONS_MAX,
        now=told["now"],
        days=told["days"],
        reader_name=context.reader_name or lines()["reader_unnamed"],
        addressed=addressed_words(context.addressing),
        appointment=appointment_line(sorted_mail, known.events, marked),
        items=items_block(sorted_mail.items),
        sender=sender_block(known.sender),
        thread=thread_block(known.thread),
        records=records_block(shown, known, days_read=days_read, marked=marked),
        language_name=get_language_name(context.language),
        you=READER_PRONOUN[context.language],
        mail=mail_block(mail),
    )


def _fallback(summary: str, *, language: str, read: str) -> SummaryFallback | None:
    """Why a brief's summary cannot stand, or None."""
    if not summary.strip():
        return SummaryFallback.EMPTY
    if invents_misencoding((summary,), read):
        return SummaryFallback.GARBLED
    return SummaryFallback.LANGUAGE if reads_as(language, summary) is False else None


def settle_brief(
    answer: MailBrief,
    records: tuple[Record, ...],
    sorted_mail: SortedMail,
    *,
    language: str,
    read: str,
) -> BriefedMail:
    """What is kept of a brief (see the module).

    Args:
        answer: The model's validated answer.
        records: The records it was shown, numbered.
        sorted_mail: The mail's sort: the start the collisions are computed from, and what the
            mail brings.
        language: The reader's language, a backend code.
        read: Everything the brief was given to read (its prompt).

    Returns:
        The brief as a row keeps it.
    """
    start, was = sorted_mail.event_start, sorted_mail.event_was
    listed, refused = keep_proposals(answer.actions, records, sorted_mail.items)
    # The event moved is identified: every OTHER event its new time runs into is in the way,
    # never what the mail changes (measured 2026-11-24: shown a weekly meeting in the way, a
    # brief proposed to change it).
    in_the_way = set(overlapping(start, records, was=was)) if moved_event(records, was) else set()
    proposals = tuple(
        proposal
        for proposal in listed
        if not (proposal.kind.value.startswith("event_") and proposal.record in in_the_way)
    )
    refused += tuple(
        f"{proposal.kind.value}:{proposal.record.ref}"
        for proposal in listed
        if proposal not in proposals and proposal.record is not None
    )
    summary, repaired = without_refs(answer.summary, records, sorted_mail.items)
    fallback = _fallback(summary, language=language, read=read)
    return BriefedMail(
        summary=sorted_mail.summary if fallback is not None else summary,
        proposals=proposals,
        refused=refused,
        refs_repaired=repaired,
        collides=collisions(proposals, start, records, was=was),
        fallback=fallback,
    )


async def brief_mail(
    mail: MailForModel,
    context: SortContext,
    sorted_mail: SortedMail,
    known: MailContext,
    *,
    user_id: UUID,
    tokens: BaseCallbackHandler,
) -> BriefedMail:
    """Ask the brief's slot about one mail and what is known around it, and settle the answer.

    The tokens are recorded by the caller's ``tokens`` handler — the run's accounting, which
    bills them to the person (``LLM_SPEND_ROADS``: CALLER); both ceilings are asked at the
    door, which raises ``UsageLimitExceededError`` past one.

    Args:
        mail: The mail.
        context: What the code knows of the reader.
        sorted_mail: Its sort.
        known: What was read around it (``context.read_context``).
        user_id: The person whose mail it is.
        tokens: What records the call's tokens: the run's ``TokenTrackingCallback`` (a bench
            passes a ``TokenCaptureHandler``).

    Returns:
        The settled brief.

    Raises:
        UsageLimitExceededError: A spending ceiling refused the call: nothing was asked.
        StructuredOutputError: The model gave no answer the schema reads.
    """
    records = shown_records(known, sorted_mail)
    prompt = render_brief_prompt(mail, context, sorted_mail, known, records)
    config = short_answer_config(MAIL_ANALYSIS_BRIEF_LLM_TYPE)
    llm = get_llm(MAIL_ANALYSIS_BRIEF_LLM_TYPE, config_override=config)
    answer = await get_structured_output(
        llm,
        single_call_messages(prompt),
        MailBrief,
        config.provider,
        node_name=BRIEF_NODE,
        user_id=user_id,
        config=RunnableConfig(callbacks=[tokens]),
    )
    return settle_brief(answer, records, sorted_mail, language=context.language, read=prompt)


__all__ = [
    "BRIEF_NODE",
    "BRIEF_PROMPT",
    "BriefedMail",
    "MailBrief",
    "brief_mail",
    "render_brief_prompt",
    "settle_brief",
]
