"""The person's message as it enters a turn's state (lot 17).

It carries the instant it was written (``message_view.WRITTEN_AT_KEY``), so every
later turn reads it with that instant instead of as if it had just been said —
measured on three families, the difference between « the dentist tomorrow » being
ahead or long past. Every place a turn adds the person's words goes through here:
the turn's message, the answer to a question, the reformulation of an edit.

A message that replies to one of LIA's (the chat's Reply) carries that message
AFTER the person's words, in one frame every reader of the turn reads with the
words (ADR-381 amendment 2026-12-11): after, because the person's message vector
embeds only its first characters (``USER_MESSAGE_EMBEDDING_TRUNCATION_LENGTH``),
and a quote placed first would push their own words out of every lookup.

Every message carries an id of its own from the start (ReAct audit of 2026-12-12, C15): a
HITL resume hands the person's answer to ``Command(resume=..., update=...)``, an update
LangGraph fixed in 1.2.16 for being applied twice in some shapes. Not reproduced for LIA's
resume on the pinned version, in memory or on PostgreSQL; but an update re-applied from what
a saver serialized is a NEW object each time, and without an id the reducer appends it again.
With its id, the person's answer is applied once, whatever the version.
"""

from datetime import UTC, datetime
from functools import lru_cache
from uuid import uuid4

from langchain_core.messages import HumanMessage

from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.core.reply_context import ReplyContext
from src.infrastructure.llm.message_view import stamped_now


@lru_cache(maxsize=1)
def _lines() -> dict[str, str]:
    """The funnel's one-line scaffolds, read once from the prompt store."""
    return dict(parse_prompt_sections(read_prompt_file("person_message_lines"), 2))


def reply_frame(reply: ReplyContext) -> str:
    """The line a reply's quoted message is read with, after the person's words.

    Args:
        reply: The message the person answers, as the server read it.

    Returns:
        The frame: LIA named as its author, its instant, the quote, the cut said.
    """
    template = _lines()["reply_frame_cut" if reply.cut else "reply_frame"]
    return template.format(written=reply.written_label, quote=reply.quote)


def person_message(text: str, reply: ReplyContext | None = None) -> HumanMessage:
    """The person's words, stamped with the instant they reach the turn.

    Args:
        text: What the person said (or the reformulation standing for it).
        reply: The message of LIA's they answer, when they chose one.

    Returns:
        A ``HumanMessage`` carrying its own id and its write instant, and the quoted
        message's frame after the words when there is one.
    """
    content = f"{text}\n{reply_frame(reply)}" if reply is not None else text
    return stamped_now(HumanMessage(content=content, id=str(uuid4())), datetime.now(UTC))
