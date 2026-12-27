"""Conversation search tool — what was SAID, word for word, in any discussion.

Long-term memory (ADR-313) holds what LIA DISTILLED from past conversations; this
lookup returns what was said, verbatim, through the door the history search field
asks too (``conversations.discussion_search``): every discussion the chat still
shows, and what the exchange history kept of one since reset or deleted (ADR-417).
No model call: the passages are the real messages, cut around the words.

Every passage says WHO said it and WHEN, on the person's clock, and in which
discussion: what was said is never a fact, and the model needs both to attribute it
and to tell which of two passages is the latest. A search narrows by words — every
one given, in any order —, by a period, by its author; it resumes after the last
passage it served; and it reads what was said around a passage, in the discussion it
was said in. A search of several words that finds nothing says which of them no
message holds: a model told nothing drops the wrong word, or gives up.

Read-only, no HITL, no OAuth — the discussions belong to the person. The run's own
question is left out: it is archived before the run (ADR-117) and would be its first
match. The messages are technical English the model rewords (ADR-256).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, tzinfo
from typing import Annotated, Any
from uuid import UUID

import structlog
from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg

from src.core.config import settings
from src.core.constants import (
    CONVERSATION_SEARCH_AROUND_CHARS,
    CONVERSATION_SEARCH_AROUND_SPAN,
    CONVERSATION_SEARCH_EXCERPT_CHARS,
    CONVERSATION_SEARCH_MAX_LENGTH,
    CONVERSATION_SEARCH_MIN_LENGTH,
)
from src.core.conversation_target import ConversationKind
from src.core.run_config import run_id_of
from src.core.sql_search import search_words
from src.core.time_utils import resolve_user_timezone
from src.domains.agents.constants import AGENT_MEMORY
from src.domains.agents.context.runtime_context import LiaRuntimeContext, tool_runtime_context
from src.domains.agents.display.passage import passage_excerpt
from src.domains.agents.memory.catalogue_manifests import (
    CONVERSATION_SEARCH_AROUND_DESCRIPTION,
    CONVERSATION_SEARCH_END_DESCRIPTION,
    CONVERSATION_SEARCH_MAX_RESULTS_DESCRIPTION,
    CONVERSATION_SEARCH_OLDER_THAN_DESCRIPTION,
    CONVERSATION_SEARCH_QUERY_DESCRIPTION,
    CONVERSATION_SEARCH_SAID_BY_DESCRIPTION,
    CONVERSATION_SEARCH_START_DESCRIPTION,
    CONVERSATION_SPEAKERS,
    ConversationSpeaker,
)
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.decorators import read_tool
from src.domains.agents.tools.lookup_parameters import bounded_count, read_period
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.runtime_helpers import validate_runtime_config
from src.domains.conversations.discussion_search import (
    DiscussionHit,
    DiscussionSearchPage,
    position_of,
    read_around,
    search_discussions,
    words_never_said,
)
from src.domains.conversations.exchange_history import exchange_history_enabled
from src.domains.conversations.exchange_history_models import ExchangeAuthor
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)

#: The model's word for who said a passage → the history's own.
_AUTHORS = {"person": ExchangeAuthor.PERSON, "assistant": ExchangeAuthor.LIA}
#: What a discussion deleted since is called: its title left with it.
_DELETED_DISCUSSION = "deleted discussion"
_HISTORY_OFF = (
    " The user's exchange history is switched off in their settings: only the "
    "discussions still open were read, never what was said in one since reset or "
    "deleted."
)


@dataclass(frozen=True, slots=True)
class _Asked:
    """What a search asks, read from the call's parameters."""

    needle: str | None
    author: ExchangeAuthor | None
    since: datetime | None
    until: datetime | None
    #: The last passage a previous page served, which this one resumes after.
    older_than: UUID | None


def _refusal(message: str, code: ToolErrorCode) -> UnifiedToolOutput:
    return UnifiedToolOutput.failure(message=message, error_code=code.value)


def _discussion(hit: DiscussionHit) -> str:
    """Where a message was said, in the model's words."""
    if hit.conversation_kind is None:
        return _DELETED_DISCUSSION
    if hit.conversation_kind is ConversationKind.SECONDARY:
        return hit.conversation_title or "secondary"
    return "main"


def _passage(hit: DiscussionHit, zone: tzinfo, *, needle: str, width: int) -> dict[str, object]:
    """One message as the model reads it: who said it, when, where, and its words."""
    passage: dict[str, object] = {
        "ref": str(hit.message_id),
        "discussion": _discussion(hit),
        "said_by": "person" if hit.role == "user" else "assistant",
        "said_at": hit.created_at.astimezone(zone).isoformat(timespec="minutes"),
        "excerpt": passage_excerpt(hit.content, needle, width),
    }
    if hit.automated:
        passage["routine_instruction"] = True
    return passage


def _given(value: str | None) -> str | None:
    """A parameter as it was given: a blank is a model's way of leaving one out."""
    return value if value is not None and value.strip() else None


def _handle(ref: str) -> UUID | None:
    """A passage's handle as the identifier it stands for, or None when it is none."""
    try:
        return UUID(ref.strip())
    except ValueError:
        return None


def _no_such_handle(parameter: str) -> UnifiedToolOutput:
    return _refusal(
        f"'{parameter}' is not a passage ref: pass a 'ref' this lookup returned. "
        "Nothing was read.",
        ToolErrorCode.INVALID_INPUT,
    )


def _unknown_passage() -> UnifiedToolOutput:
    return _refusal(
        "No passage of the user's discussions has this ref: pass a 'ref' this lookup "
        "returned. Nothing was read.",
        ToolErrorCode.NOT_FOUND,
    )


def _asked(
    query: str | None,
    said_by: str | None,
    start_date: str | None,
    end_date: str | None,
    older_than: str | None,
    zone: tzinfo,
) -> _Asked | UnifiedToolOutput:
    """Read what a search asks, or the typed refusal to return as is."""
    last = _handle(older_than) if older_than is not None else None
    if older_than is not None and last is None:
        return _no_such_handle("older_than")
    needle = (query or "").strip() or None
    if needle is not None and not (
        CONVERSATION_SEARCH_MIN_LENGTH <= len(needle) <= CONVERSATION_SEARCH_MAX_LENGTH
    ):
        return _refusal(
            f"Give the words to find, {CONVERSATION_SEARCH_MIN_LENGTH} to "
            f"{CONVERSATION_SEARCH_MAX_LENGTH} characters, or none. Nothing was searched.",
            ToolErrorCode.INVALID_INPUT,
        )
    if said_by is not None and said_by not in _AUTHORS:
        return _refusal(
            f"Unknown said_by; accepted: {', '.join(CONVERSATION_SPEAKERS)}. "
            "Nothing was searched.",
            ToolErrorCode.INVALID_PARAM_VALUE,
        )
    period = read_period(start_date, end_date, zone, now=datetime.now(UTC), default_days=None)
    if isinstance(period, UnifiedToolOutput):
        return period
    return _Asked(
        needle=needle,
        author=_AUTHORS[said_by] if said_by is not None else None,
        since=period[0],
        until=period[1],
        older_than=last,
    )


async def _read_around(user_id: UUID, ref: str, zone: tzinfo) -> UnifiedToolOutput:
    """What was said around a passage, oldest first."""
    asked = _handle(ref)
    if asked is None:
        return _no_such_handle("around")
    async with get_db_context() as db:
        around = await read_around(db, user_id, asked, span=CONVERSATION_SEARCH_AROUND_SPAN)
    if around is None:
        return _unknown_passage()
    passages = []
    for hit in around.hits:
        passage = _passage(hit, zone, needle="", width=CONVERSATION_SEARCH_AROUND_CHARS)
        if hit.message_id == around.anchor:
            passage["asked"] = True
        passages.append(passage)
    # Counts only: the words and the messages are the person's.
    logger.info(
        "conversation_search_tool_read_around",
        user_id=str(user_id),
        read=len(passages),
        earlier=around.earlier,
        later=around.later,
    )
    message = (
        f"What was said around the passage, oldest first ({len(passages)} message(s)); "
        "the passage itself is marked 'asked'."
        + (" More was said before: read around the first one." if around.earlier else "")
        + (" More was said after: read around the last one." if around.later else "")
    )
    return UnifiedToolOutput.data_success(
        message=message,
        structured_data={
            "passages": passages,
            "count": len(passages),
            "earlier": around.earlier,
            "later": around.later,
        },
    )


def _nothing_found(never_said: tuple[str, ...] | None, asked_words: int) -> str:
    """Why a search found nothing, in the model's words.

    It speaks of the messages READ: a search narrowed to a period or to one author read
    those alone, and says nothing of what was said outside them.

    Args:
        never_said: The words of the search no message holds; empty when each is held
            by one; None when the search was not asked why (one word, or a later page).
        asked_words: How many words the search held.
    """
    if never_said is None:
        return "No past message matches."
    if not never_said:
        return (
            "No message read holds every word of the query together, though each word "
            "is held by one: search again with fewer words."
        )
    if len(never_said) == asked_words:
        return (
            "No message read holds any word of the query: search again with the words "
            "more likely written."
        )
    absent = ", ".join(f"'{word}'" for word in never_said)
    return (
        f"No message read holds every word of the query, and none holds: {absent}. "
        "Search again without them, or with the words more likely written."
    )


def _found(
    page: DiscussionSearchPage,
    asked: _Asked,
    zone: tzinfo,
    *,
    history_on: bool,
    never_said: tuple[str, ...] | None = None,
) -> UnifiedToolOutput:
    """A page of a search as the model reads it, a history left out said beside it."""
    passages = [
        _passage(hit, zone, needle=asked.needle or "", width=CONVERSATION_SEARCH_EXCERPT_CHARS)
        for hit in page.hits
    ]
    data: dict[str, object] = {
        "passages": passages,
        "count": len(passages),
        "more": page.has_more,
    }
    if not passages:
        message = _nothing_found(never_said, len(search_words(asked.needle or "")))
        if never_said is not None:
            data["words_not_found"] = list(never_said)
    else:
        message = f"{len(passages)} past message(s) match, newest first." + (
            " More, older ones exist: pass the last passage's ref as older_than, with the "
            "same other parameters, to read them."
            if page.has_more
            else ""
        )
    return UnifiedToolOutput.data_success(
        message=message + ("" if history_on else _HISTORY_OFF), structured_data=data
    )


def _emptied_by_its_words(page: DiscussionSearchPage, asked: _Asked) -> str | None:
    """The words of a search that found nothing because of them, or None.

    Only a FIRST page that is empty is the whole search's answer, and only several
    words can empty one by not meeting: one word alone was simply never said.
    """
    if page.hits or asked.older_than is not None or asked.needle is None:
        return None
    return asked.needle if len(search_words(asked.needle)) > 1 else None


async def _search(
    user_id: UUID, asked: _Asked, *, limit: int, run_id: str | None, zone: tzinfo
) -> UnifiedToolOutput:
    """A page of what was said, newest first, narrowed as asked."""
    async with get_db_context() as db:
        before = None
        if asked.older_than is not None:
            before = await position_of(db, user_id, asked.older_than)
            if before is None:
                return _unknown_passage()
        page = await search_discussions(
            db,
            user_id,
            asked.needle,
            limit=limit,
            before=before,
            excluding_run=run_id,
            said_by=asked.author,
            since=asked.since,
            until=asked.until,
        )
        never_said: tuple[str, ...] | None = None
        if (unmet := _emptied_by_its_words(page, asked)) is not None:
            # Narrowed as the search was, this run left out: its own question, archived
            # before it, holds every word it asks about.
            never_said = await words_never_said(
                db,
                user_id,
                unmet,
                excluding_run=run_id,
                said_by=asked.author,
                since=asked.since,
                until=asked.until,
            )
        history_on = await exchange_history_enabled(db, user_id)
    # Counts only: the words and the messages are the person's.
    logger.info(
        "conversation_search_tool_completed",
        user_id=str(user_id),
        found=len(page.hits),
        more=page.has_more,
        limit=limit,
        worded=asked.needle is not None,
        history_read=history_on,
        absent_word_count=len(never_said) if never_said is not None else None,
    )
    return _found(page, asked, zone, history_on=history_on, never_said=never_said)


@read_tool(name="search_conversations", agent_name=AGENT_MEMORY)
async def search_conversations_tool(
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg],
    query: Annotated[str | None, CONVERSATION_SEARCH_QUERY_DESCRIPTION] = None,
    said_by: Annotated[ConversationSpeaker | None, CONVERSATION_SEARCH_SAID_BY_DESCRIPTION] = None,
    start_date: Annotated[str | None, CONVERSATION_SEARCH_START_DESCRIPTION] = None,
    end_date: Annotated[str | None, CONVERSATION_SEARCH_END_DESCRIPTION] = None,
    around: Annotated[str | None, CONVERSATION_SEARCH_AROUND_DESCRIPTION] = None,
    older_than: Annotated[str | None, CONVERSATION_SEARCH_OLDER_THAN_DESCRIPTION] = None,
    max_results: Annotated[int | None, CONVERSATION_SEARCH_MAX_RESULTS_DESCRIPTION] = None,
) -> UnifiedToolOutput:
    """Read what was said in the user's past conversations, word for word.

    Args:
        runtime: LangChain tool runtime (injected).
        query: The words to find, every one of them, in any order; none reads every
            message asked for otherwise.
        said_by: Keep what the person said, or what LIA did.
        start_date: Said on or after this day.
        end_date: Said on or before this day.
        around: A passage's ref: read what was said around it, asked alone.
        older_than: The last passage's ref: the next, older page of the same search.
        max_results: Result ceiling, clamped to
            ``settings.conversation_search_tool_max_results``.

    Returns:
        UnifiedToolOutput with ``{passages: [...], count, more}``, newest first, and
        ``words_not_found`` when several words found nothing — or
        ``{passages, count, earlier, later}``, oldest first, around a passage; a typed
        failure when a parameter cannot be read or names nothing.
    """
    config = validate_runtime_config(runtime, "search_conversations_tool")
    if isinstance(config, UnifiedToolOutput):
        return config
    user_id = UUID(str(config.user_id))
    zone = resolve_user_timezone(tool_runtime_context(runtime))
    # A blank is no value (the date contract reads its bounds the same way): what a
    # model leaves out as « "" » is repaired here, never refused.
    passage, last = _given(around), _given(older_than)
    author, words = _given(said_by), _given(query)
    if passage is not None:
        others = (words, author, _given(start_date), _given(end_date), last)
        if any(value is not None for value in others):
            return _refusal(
                "'around' is asked alone: call again with it and no other filter. "
                "Nothing was read.",
                ToolErrorCode.INVALID_INPUT,
            )
        return await _read_around(user_id, passage, zone)
    asked = _asked(words, author, start_date, end_date, last, zone)
    if isinstance(asked, UnifiedToolOutput):
        return asked
    return await _search(
        user_id,
        asked,
        limit=bounded_count(max_results, settings.conversation_search_tool_max_results),
        run_id=run_id_of(runtime.config) or None,
        zone=zone,
    )


__all__ = ["search_conversations_tool"]
