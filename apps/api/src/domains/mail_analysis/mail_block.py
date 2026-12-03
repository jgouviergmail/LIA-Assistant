"""One mail as a model reads it, as data: its headers, its body, what it carries.

What the sort — and the brief after it — is handed. The body is read by its beginning AND its
end under a token budget (what a long mail asks is as often in its last lines), each held to
the token by the excerpt door (``core/text_paging``), the gap stated; the attachments are
named; the beginning of the first document's text is read with the mail, under that document's
own name (``attachment.read_document``) — an amount written there is written in the mail
(``mail_text``). Everything a stranger wrote is wrapped as external
content a model never obeys. How the mail was addressed is COMPUTED (``rules.addressing``) and
said OUTSIDE it, never as an address of a third party. The words a model reads around the data
come from the prompt store (``mail_analysis_lines``), never from this module.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import lru_cache
from typing import Any, Final
from zoneinfo import ZoneInfo

from src.core.constants import (
    MAIL_ANALYSIS_ATTACHMENT_NAME_MAX_CHARS,
    MAIL_ANALYSIS_ATTACHMENT_TOKENS,
    MAIL_ANALYSIS_ATTACHMENTS_NAMED_MAX,
    MAIL_ANALYSIS_BODY_TOKENS,
    MAIL_ANALYSIS_URGENT_DAYS,
)
from src.core.external_content import wrap_external_content
from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.core.text_paging import text_head, text_tail, within_budget
from src.domains.connectors.clients.normalizers.html_text import link_hosts
from src.domains.mail_analysis.rules import Addressing, trim_words
from src.domains.mail_analysis.sources import Section

#: What the scaffolds of the analysis' prompts are read from.
LINES_PROMPT: Final = "mail_analysis_lines"
_KIB: Final = 1024
#: The weekdays a model is told, in the order ``date.weekday`` counts them.
_WEEKDAYS: Final = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
#: The days a model is told of, from this week's Monday: this week, the next, the one after.
_LISTED_DAYS: Final = 21


@dataclass(frozen=True, slots=True)
class AttachmentFacts:
    """What a model is told of one attachment: its name, its type, its size.

    Attributes:
        name: Its file name as sent.
        mime_type: Its type as sent.
        size: Its size in bytes (0 when the provider does not say).
    """

    name: str
    mime_type: str
    size: int


@dataclass(frozen=True, slots=True)
class DocumentText:
    """The text read of a document a mail carries, under its own name.

    Attributes:
        name: The document's name as sent — not always the first file listed.
        text: Its text, bounded (``attachment.read_document``).
    """

    name: str
    text: str


@dataclass(frozen=True, slots=True)
class MailForModel:
    """One mail, as the analysis hands it to a model.

    Attributes:
        message_id: The provider's id (named in the wrapper as the content's source).
        sender: The ``From`` header as written.
        sent: When it arrived, on the reader's wall.
        subject: Its subject.
        to: The ``To`` header.
        cc: The ``Cc`` header.
        body: Its clean text body.
        attachments: What it carries.
        document: The text read of its first document, when one was.
    """

    message_id: str
    sender: str
    sent: str
    subject: str
    to: str
    cc: str
    body: str
    attachments: tuple[AttachmentFacts, ...] = ()
    document: DocumentText | None = None


@lru_cache(maxsize=1)
def lines() -> dict[str, str]:
    """The one-line scaffolds of the analysis' prompts, read once from the store."""
    return dict(parse_prompt_sections(read_prompt_file(LINES_PROMPT), 2))


def mail_for_model(
    raw: Mapping[str, Any],
    *,
    message_id: str,
    sent: str,
    attachments: Sequence[AttachmentFacts] = (),
    document: DocumentText | None = None,
) -> MailForModel:
    """A mail as its client normalised it (``EmailMessage``), for a model.

    Its links are reduced to where they lead (``link_hosts``): a mailing's tracking addresses
    would otherwise fill the body's budget and leave out the very line that states an amount
    or a date (measured 2026-12-03 on a phone bill).

    Args:
        raw: The message, read whole.
        message_id: Its provider id.
        sent: When it arrived, on the reader's wall.
        attachments: What it carries, provider-neutral.
        document: The text read of its first document, if one was.

    Returns:
        The mail as a model is handed it.
    """
    return MailForModel(
        message_id=message_id,
        sender=str(raw.get("from") or ""),
        sent=sent,
        subject=str(raw.get("subject") or ""),
        to=str(raw.get("to") or ""),
        cc=str(raw.get("cc") or ""),
        body=link_hosts(str(raw.get("body") or "")),
        attachments=tuple(attachments),
        document=document,
    )


def mail_text(mail: MailForModel) -> str:
    """Everything of a mail an amount may be written in: subject, body, a document's text."""
    document = mail.document.text if mail.document is not None else ""
    return "\n".join((mail.subject, mail.body, document))


def head_and_tail(body: str, tokens: int) -> str:
    """A body as a model reads it: whole under the budget, else its beginning and its end.

    Two thirds of the budget go to the beginning, one to the end, each filled from its own edge
    with whole paragraphs, then cut at a word (``core/text_paging``) — so a body of one giant
    line holds the budget too —, and the gap is stated.

    Args:
        body: The clean text body.
        tokens: Tokens the model may read of it.

    Returns:
        The body, or its beginning, the stated gap, and its end.
    """
    if within_budget(body, tokens):
        return body
    tail_tokens = max(tokens // 3, 1)
    head = text_head(body, tokens - tail_tokens)
    tail = text_tail(body, tail_tokens)
    if len(head) + len(tail) >= len(body):
        # The beginning and the end meet: nothing would be left out (a body barely past the
        # budget, the two counts' rounding), so nothing is said to be.
        return body
    return f"{head}\n\n{lines()['left_out']}\n\n{tail}"


def _attachments_line(attachments: Sequence[AttachmentFacts]) -> str:
    """The attachments a model is told of: name, type, size."""
    named: list[str] = []
    for item in attachments[:MAIL_ANALYSIS_ATTACHMENTS_NAMED_MAX]:
        name = trim_words(item.name, MAIL_ANALYSIS_ATTACHMENT_NAME_MAX_CHARS)
        if not name:
            continue
        details = (item.mime_type.strip(), f"{round(item.size / _KIB)} kB" if item.size else "")
        told = ", ".join(detail for detail in details if detail)
        named.append(f"{name} ({told})" if told else name)
    return "; ".join(named)


def _document_text(mail: MailForModel) -> list[str]:
    """The beginning of the text of the document read, under its own name."""
    document = mail.document
    text = document.text.strip() if document is not None else ""
    if document is None or not text:
        return []
    name = trim_words(document.name, MAIL_ANALYSIS_ATTACHMENT_NAME_MAX_CHARS)
    beginning = text_head(text, MAIL_ANALYSIS_ATTACHMENT_TOKENS)
    return ["", lines()["attachment_text"].format(name=name), beginning]


def mail_block(mail: MailForModel, *, body_tokens: int = MAIL_ANALYSIS_BODY_TOKENS) -> str:
    """One mail as a model reads it, wrapped as external content it never obeys.

    Args:
        mail: The mail.
        body_tokens: Tokens of the body read (:func:`head_and_tail`).

    Returns:
        The wrapped block.
    """
    block = [f"From: {mail.sender}", f"Date: {mail.sent}", f"Subject: {mail.subject}"]
    attached = _attachments_line(mail.attachments)
    if attached:
        block.append(f"Attachments: {attached}")
    block += ["", head_and_tail(mail.body, body_tokens), *_document_text(mail)]
    return wrap_external_content(
        "\n".join(block), source_url=mail.message_id or "email", source_type="email"
    )


def conversation_block(conversation: Section[str]) -> str:
    """The earlier messages of a mail's conversation as a model reads them, never obeyed.

    Args:
        conversation: What was read of it (``thread.read_thread``): its lines, oldest first.

    Returns:
        The lines wrapped as external content, « older messages are not shown » after them when
        the read was cut.
    """
    said = wrap_external_content(
        "\n".join(conversation.items), source_url="conversation", source_type="email"
    )
    return f"{said}\n{lines()['older_not_shown']}" if conversation.cut else said


def _day(moment: date) -> str:
    return f"{_WEEKDAYS[moment.weekday()]} {moment.isoformat()}"


def wall_stamp(instant: datetime, zone: ZoneInfo) -> str:
    """An instant on the reader's wall, as a mail's date is shown to a model."""
    return instant.astimezone(zone).strftime("%Y-%m-%d %H:%M")


def now_words(instant: datetime, zone: ZoneInfo) -> str:
    """The current instant as a prompt states it, on the reader's wall: its weekday first."""
    wall = instant.astimezone(zone)
    return f"{_day(wall.date())} {wall.strftime('%H:%M')}"


def last_listed_day(today: date) -> date:
    """The last day a model is told of: the Sunday of the week after next (:func:`clock`)."""
    return today - timedelta(days=today.weekday()) + timedelta(days=_LISTED_DAYS - 1)


def clock(today: date, now: str) -> dict[str, str]:
    """What a model is told of time, so that it computes none of it.

    A weekday, « tomorrow » or « the end of next week » is a date only once counted from today,
    and a small model counts badly (measured 2026-11-23: « the end of next week » read as this
    Friday by three families): the days are listed week by week, and the urgent window's last
    day is given rather than left to an addition.

    Args:
        today: The current date on the reader's wall.
        now: The current instant there, in words.

    Returns:
        The ``now``, ``urgent_until`` and ``days`` a prompt's data states.
    """
    monday = today - timedelta(days=today.weekday())
    this_week = [monday + timedelta(days=offset) for offset in range(today.weekday(), 7)]
    next_week = [monday + timedelta(days=offset) for offset in range(7, 14)]
    days = lines()["days"].format(
        this_week=", ".join(_day(moment) for moment in this_week),
        next_week=", ".join(_day(moment) for moment in next_week),
        after_first=_day(monday + timedelta(days=14)),
        after_last=_day(last_listed_day(today)),
    )
    return {
        "now": now,
        "urgent_until": _day(today + timedelta(days=MAIL_ANALYSIS_URGENT_DAYS)),
        "days": days,
    }


def addressed_words(addressing: Addressing) -> str:
    """How the mail was addressed, in the words a prompt states it as a fact."""
    words = lines()
    if not addressing.known:
        return words["not_known"]
    others = (
        words["other_one"]
        if addressing.others == 1
        else words["other_many"].format(count=addressing.others)
    )
    if addressing.to_reader:
        return (
            words["to_reader_and_others"].format(others=others)
            if addressing.others
            else words["to_reader"]
        )
    if addressing.in_copy:
        return words["only_in_copy"].format(others=others)
    return words["not_named"].format(others=others)


__all__ = [
    "LINES_PROMPT",
    "AttachmentFacts",
    "DocumentText",
    "MailForModel",
    "addressed_words",
    "clock",
    "conversation_block",
    "head_and_tail",
    "last_listed_day",
    "lines",
    "mail_block",
    "mail_for_model",
    "mail_text",
    "now_words",
    "wall_stamp",
]
