"""Read the archived answer a person replies to, for the turn that answers it.

The browser names a message (``ReplyToRequest``); this module reads it from the
archive — one visible answer of LIA, in the discussion the request is written in,
of the account sending it — before the request itself is archived, so a refused
reference leaves no row behind. What a model reads of it is what a model read of
it then: its archived model view when it has one, else LIA's words as the exchange
history takes them, whole up to ``chat_reply_quote_max_tokens`` and its beginning
past it (ADR-381 amendment 2026-12-11). The words of an answer holding what LIA
drew — an HTML document, or Markdown carrying its cards — may show what a tool
fetched: they reach the person's turn as words marked as external data, never as
markup, never as the person's own instruction.
"""

from __future__ import annotations

import asyncio
import re
from datetime import tzinfo
from uuid import UUID

import structlog
from langchain_core.messages import AIMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import REPLY_EXCERPT_MAX_CHARS
from src.core.external_content import wrap_external_content
from src.core.html_markdown import html_to_markdown, is_html_document
from src.core.markup_detection import carries_lia_markup, lia_markup_start
from src.core.reply_context import ReplyContext, ReplyToRequest, ReplyUnavailable
from src.core.text_paging import text_head, within_budget
from src.domains.agents.display.plain_text import markdown_to_plain_text
from src.domains.conversations.exchange_history import words_of
from src.domains.conversations.exchange_history_models import ExchangeAuthor
from src.domains.conversations.message_reads import visible_only
from src.domains.conversations.models import Conversation, ConversationMessage
from src.infrastructure.llm.message_view import MODEL_VIEW_KEY, model_view_content, written_label

logger = structlog.get_logger(__name__)

_SPACES = re.compile(r"\s+")


async def resolve_reply(
    db: AsyncSession,
    user_id: UUID,
    conversation_id: UUID,
    request: ReplyToRequest,
    zone: tzinfo,
) -> ReplyContext:
    """Read the answer a request replies to, as the turn's model will quote it.

    Args:
        db: The request's session (one read, nothing written).
        user_id: The account sending the request.
        conversation_id: The discussion the request is written in.
        request: The message the browser named.
        zone: The person's display zone, in which the message is dated.

    Returns:
        The reading of that message.

    Raises:
        ReplyUnavailable: No visible answer of LIA with that id in this discussion of
            this account, or one with no words.
    """
    statement = visible_only(
        select(
            ConversationMessage.created_at,
            ConversationMessage.content,
            ConversationMessage.message_metadata,
        )
        .join(Conversation, Conversation.id == ConversationMessage.conversation_id)
        .where(
            ConversationMessage.id == UUID(request.message_id),
            ConversationMessage.conversation_id == conversation_id,
            ConversationMessage.role == "assistant",
            Conversation.user_id == user_id,
            Conversation.deleted_at.is_(None),
        ),
        include_hidden=False,
    )
    row = (await db.execute(statement)).one_or_none()
    if row is None:
        raise ReplyUnavailable()
    words, shows_data = await _model_words(row.content or "", row.message_metadata)
    if not words:
        raise ReplyUnavailable()
    bound = settings.chat_reply_quote_max_tokens
    cut = not within_budget(words, bound)
    head = text_head(words, bound).rstrip() if cut else words
    return ReplyContext(
        message_id=UUID(request.message_id),
        written_at=row.created_at,
        written_label=written_label(row.created_at, zone),
        # A card shows tool data (a mail, a page): quoted into the person's own turn
        # it stays data, as the model's view of a card says it (model_history).
        quote=(
            wrap_external_content(head, f"reply:{request.message_id}", "quoted_answer")
            if shows_data
            else head
        ),
        cut=cut,
        excerpt=_excerpt(head),
    )


async def turn_reply(
    db: AsyncSession,
    user_id: UUID,
    conversation_id: UUID,
    request: ReplyToRequest | None,
    *,
    zone: tzinfo,
    answering_question: bool,
) -> ReplyContext | None:
    """The reply a turn's request names, read before the request is archived.

    Args:
        db: The request's session.
        user_id: The account sending the request.
        conversation_id: The discussion the request is written in.
        request: The message the browser named, or None.
        zone: The person's display zone.
        answering_question: Whether the request answers a question LIA asked: words
            written after a question are its answer, and quote no other message.

    Returns:
        The reading, or None when the request names no message.

    Raises:
        ReplyUnavailable: The request answers a question, or names a message
            :func:`resolve_reply` refuses.
    """
    if request is None:
        return None
    if answering_question:
        logger.info("reply_context_refused", reason="question_pending")
        raise ReplyUnavailable()
    try:
        reply = await resolve_reply(db, user_id, conversation_id, request, zone)
    except ReplyUnavailable:
        logger.info("reply_context_refused", reason="unreadable")
        raise
    logger.info("reply_context_resolved", cut=reply.cut, quote_chars=len(reply.quote))
    return reply


async def _model_words(content: str, metadata: object) -> tuple[str, bool]:
    """What a model reads of an archived answer, and whether it shows tool data.

    Its archived model view when it has one (already marking what is external);
    else LIA's words. An answer holding what LIA drew — an HTML document, or
    Markdown carrying its cards or an app — may show what a tool fetched and
    carries no mark of it: it is read as data (fails closed), and as words.
    """
    if isinstance(metadata, dict) and MODEL_VIEW_KEY in metadata:
        view = model_view_content(
            AIMessage(content=content, additional_kwargs={MODEL_VIEW_KEY: metadata[MODEL_VIEW_KEY]})
        )
        if view is not None:
            return view.strip(), False
    document = is_html_document(content)
    if document or not carries_lia_markup(content):
        return (await words_of(ExchangeAuthor.LIA, content)).strip(), document
    return await _words_beside_markup(content), True


async def _words_beside_markup(content: str) -> str:
    """A Markdown answer carrying LIA's markup, as words.

    Its prose as written, then what it drew from the first tag of the vocabulary on,
    converted as an HTML document's words are: markup quoted into the person's turn
    would spend the bound on tags, and is markup a model may write back as a card no
    renderer drew. Converting the prose too would escape its Markdown.
    """
    start = lia_markup_start(content)
    if start is None:
        return content.strip()
    # CPU work, as for a document (``words_of``): off the event loop.
    drawn = await asyncio.to_thread(html_to_markdown, content[start:])
    return "\n\n".join(part for part in (content[:start].strip(), drawn.strip()) if part)


def _excerpt(quote: str) -> str:
    """The quote as one short line of text, cut at a word with an ellipsis."""
    plain = _SPACES.sub(" ", markdown_to_plain_text(quote)).strip()
    if len(plain) <= REPLY_EXCERPT_MAX_CHARS:
        return plain
    head = plain[: REPLY_EXCERPT_MAX_CHARS - 1]
    if " " in head:
        head = head.rsplit(" ", 1)[0]
    return f"{head.rstrip()}…"
