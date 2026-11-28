"""The earlier messages of a mail's conversation, as the sort and the brief read them.

Read ONCE per mail, before its sort: « OK for Thursday » says which Thursday only with what it
answers (measured, ``scripts/mail_analysis/corpus.py``, fifth round), and the brief reads the
same lines.

What was said BEFORE the mail — never the mail itself, never what came after (a mail of the whole
inbox may be older than its answer) — the newest kept, oldest first. A line is when (on the
reader's wall), who (a name, « the reader » for their own message, never an address: a header
with no name says « someone »), and what (the provider's preview, else the subject). The read is
the mailbox's one conversation door (``conversations_of``, ADR-379): headers alone, a
conversation it could not read ABSENT — said ``unavailable``, never « none ».
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from datetime import datetime
from email.utils import parseaddr
from typing import Any, Protocol
from zoneinfo import ZoneInfo

import structlog

from src.core.constants import (
    MAIL_ANALYSIS_CONTEXT_TIMEOUT_SECONDS,
    MAIL_ANALYSIS_THREAD_LINE_MAX_CHARS,
    MAIL_ANALYSIS_THREAD_MESSAGES_MAX,
)
from src.core.mail_vocabulary import SENT_LABEL, instant_of, labels_of
from src.domains.connectors.clients.mail_conversation import Conversation
from src.domains.mail_analysis.mail_block import lines
from src.domains.mail_analysis.rules import trim_words
from src.domains.mail_analysis.sources import Section

logger = structlog.get_logger(__name__)


class ConversationReader(Protocol):
    """What reading a mail's conversation needs of a mailbox."""

    async def conversations_of(
        self, messages: Sequence[Mapping[str, Any]], max_messages: int
    ) -> dict[str, Conversation]:
        """The conversations of listed messages (``EmailClientProtocol.conversations_of``)."""
        ...


def _instant(message: Mapping[str, Any]) -> datetime | None:
    return instant_of(message.get("internalDate"))


def _writer(message: Mapping[str, Any]) -> str:
    # Every provider's conversation labels the reader's own messages so (``mail_conversation``).
    if SENT_LABEL in labels_of(message):
        return lines()["thread_reader"]
    name = " ".join(parseaddr(str(message.get("from") or ""))[0].split())
    return name or lines()["thread_unnamed"]


def _line(message: Mapping[str, Any], at: datetime, zone: ZoneInfo) -> str:
    said = str(message.get("snippet") or "").strip() or str(message.get("subject") or "")
    text = trim_words(said, MAIL_ANALYSIS_THREAD_LINE_MAX_CHARS)
    return f"{at.astimezone(zone).strftime('%Y-%m-%d %H:%M')} {_writer(message)}: {text}"


def _earlier(conversation: Conversation, mail: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The messages said before the mail, oldest first."""
    received = _instant(mail)
    earlier = []
    for message in conversation.messages:
        at = _instant(message)
        if message.get("id") == mail.get("id") or at is None:
            continue
        if received is None or at < received:
            earlier.append(message)
    return earlier


def thread_lines(
    conversation: Conversation, mail: Mapping[str, Any], zone: ZoneInfo, *, max_lines: int
) -> tuple[str, ...]:
    """The newest ``max_lines`` messages said before the mail, oldest first, one line each.

    Args:
        conversation: The mail's conversation, headers alone.
        mail: The mail.
        zone: The reader's zone.
        max_lines: How many are kept.

    Returns:
        The lines.
    """
    kept = _earlier(conversation, mail)[-max_lines:] if max_lines > 0 else []
    return tuple(_line(message, at, zone) for message in kept if (at := _instant(message)))


async def read_thread(
    mailbox: ConversationReader, mail: Mapping[str, Any], zone: ZoneInfo
) -> Section[str]:
    """The earlier messages of the mail's conversation, or why there are none.

    Args:
        mailbox: The mailbox the mail is in.
        mail: The mail, as its client read it (``threadId`` names its conversation).
        zone: The reader's zone.

    Returns:
        The lines, cut said. Never raises for a read that failed.
    """
    thread_id = str(mail.get("threadId") or "")
    # A conversation named after the mail starts with it: Gmail names a thread after its first
    # message (on the dev inbox, 16 conversations of 23 were, none contradicting it — measured
    # 2026-11-25). Nothing was said before it, so nothing is asked; where a provider's ids never
    # coincide, its conversation is read.
    if not thread_id or thread_id == str(mail.get("id") or ""):
        return Section("empty")
    try:
        async with asyncio.timeout(MAIL_ANALYSIS_CONTEXT_TIMEOUT_SECONDS):
            found = await mailbox.conversations_of([mail], MAIL_ANALYSIS_THREAD_MESSAGES_MAX + 1)
    except Exception as failure:  # noqa: BLE001 — a source that failed is said, never a crash
        logger.warning("mail_analysis_thread_unread", error_type=type(failure).__name__)
        return Section("unavailable")
    conversation = found.get(thread_id)
    if conversation is None:
        return Section("unavailable")
    earlier = _earlier(conversation, mail)
    said = thread_lines(conversation, mail, zone, max_lines=MAIL_ANALYSIS_THREAD_MESSAGES_MAX)
    if not said:
        return Section("empty")
    cut = conversation.truncated or len(earlier) > MAIL_ANALYSIS_THREAD_MESSAGES_MAX
    return Section("used", said, cut=cut)


__all__ = ["ConversationReader", "read_thread", "thread_lines"]
