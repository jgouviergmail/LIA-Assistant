"""The single construction site of the run-scoped context (ADR-231).

Lives outside ``services/orchestration/service.py`` for two reasons. That module
is frozen by the file-size ratchet at 713 logical SLOC and may only shrink, so a
seventeen-field constructor cannot live there. And keeping the mapping in one
named place makes it reviewable as a whole: it is the exact counterpart of the
``RunnableConfig(configurable={...})`` literal it will eventually replace, so the
two can be diffed against each other while both planes coexist.

The parameter names deliberately mirror the caller's local variables (``user_``
prefixes included) rather than the context's field names: this is an adapter
between the streaming service's vocabulary and the context's, and hiding that
seam would only make the call site harder to check against the bag above it.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from typing import Any

from langgraph.store.base import BaseStore

from src.core.application_origin import ApplicationOrigin
from src.core.constants import EXECUTION_ENGINES
from src.core.conversation_target import ConversationRef
from src.core.exchange_rhythm import effective_exchange_rhythm
from src.domains.agents.analysis.query_intelligence_helpers import get_qi_attr
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.effects.decisions import note_resumed_engine
from src.domains.agents.models import MessagesState
from src.infrastructure.owner_identity_reader import load_owner_identity

__all__ = ["build_runtime_context", "with_owner_identity"]


def _turn_request(state: MessagesState) -> str:
    """The request a resumed turn began with: the router's record of the turn (pure).

    A resumed turn never meets the router again, so the turn's ``query_intelligence``
    is still the one the router wrote from the person's message that opened it.
    """
    return str(get_qi_attr(dict(state), "original_query", default="") or "")


def build_runtime_context(
    *,
    state: MessagesState,
    target: ConversationRef,
    memory_store: BaseStore | None = None,
    tool_deps: Any = None,
    browser_context: Any = None,
    user_message: str = "",
    side_channel_queue: asyncio.Queue | None = None,
    user_memory_enabled: bool = False,
    user_journals_enabled: bool = False,
    user_psyche_enabled: bool = False,
    user_voice_enabled: bool = False,
    user_display_mode: str | None = None,
    user_execution_mode: str | None = None,
    user_exchange_rhythm: str | None = None,
    is_automated_source: bool = False,
    application_origin: ApplicationOrigin | None = None,
    resuming: bool = False,
    relayed_by_voice: bool = False,
) -> LiaRuntimeContext:
    """Build the context of one conversation run.

    Every argument comes from the same value the chokepoint puts in
    ``configurable``, so the two planes cannot disagree while they coexist.
    ``None`` is treated as "not supplied" for the string preferences, letting the
    context's own defaults apply — the declared language (ADR-323) and UTC for
    the timezone (``DEFAULT_TIMEZONE``), never an inline literal.

    Args:
        state: Graph state; the display name, timezone and language are read
            from it directly rather than re-passed, so the call site cannot
            forward a value that disagrees with the state it came from.
        target: The owned business identity and its admitted runtime generation.
        memory_store: Long-term memory store compiled into the graph.
        tool_deps: Tool dependency container (live object, by reference).
        browser_context: Consented geolocation and client hints, when supplied.
        user_message: Raw user message, for location-phrase detection.
        side_channel_queue: SSE side channel (live object, by reference).
        user_memory_enabled: User preference — long-term memory.
        user_journals_enabled: User preference — personal journals.
        user_psyche_enabled: User preference — psyche engine.
        user_voice_enabled: User preference — spoken replies (the response
            node's HTML gate reads it beside the display mode).
        user_display_mode: Render mode; ``None`` keeps the context default.
        user_execution_mode: The mode the turn is asked to run in; ``None`` keeps
            the default.
        user_exchange_rhythm: ``users.exchange_rhythm`` as stored; ``None`` (never
            chosen) or an unreadable value follows the instance default (ADR-311).
        is_automated_source: True for runs the user did not type.
        application_origin: Live authenticated HTTP session authority, withdrawn from
            automated or mismatched-actor runs. Never read from graph state or client hints.
        relayed_by_voice: True when the message is a voice session's delegation —
            words a voice model wrote for the person (``LiaRuntimeContext``).
        resuming: True when the run resumes an interrupted turn. Such a turn never
            meets the router again, so its engine is settled here from the state —
            the engine it started with, whatever the person chose since — and so is
            the request it began with (``turn_request``). A NEW turn's state still
            carries the previous turn's mode and analysis: never read them then.

    Returns:
        A ready-to-inject :class:`LiaRuntimeContext`.
    """
    optional: dict[str, Any] = {
        "display_mode": user_display_mode,
        "requested_execution_mode": user_execution_mode,
        "timezone": state.get("user_timezone"),
        "language": state.get("user_language"),
    }

    context = LiaRuntimeContext.for_conversation(
        target=target,
        store=memory_store,
        memory_enabled=user_memory_enabled,
        journals_enabled=user_journals_enabled,
        psyche_enabled=user_psyche_enabled,
        voice_enabled=user_voice_enabled,
        is_automated_source=is_automated_source,
        application_origin=(
            application_origin
            if not is_automated_source
            and application_origin is not None
            and application_origin.user_id == target.owner_id
            else None
        ),
        exchange_rhythm=effective_exchange_rhythm(user_exchange_rhythm),
        display_name=state.get("user_display_name"),
        deps=tool_deps,
        browser_context=browser_context,
        user_message=user_message,
        turn_request=_turn_request(state) if resuming else "",
        relayed_by_voice=relayed_by_voice,
        side_channel_queue=side_channel_queue,
        **{key: value for key, value in optional.items() if value is not None},
    )
    resumed_engine = state.get("execution_mode") if resuming else None
    if resumed_engine in EXECUTION_ENGINES:
        # The turn's record learns it too: its answer's badge names the engine.
        note_resumed_engine(context.turn_engine.settle(str(resumed_engine)))
    return context


async def with_owner_identity(context: LiaRuntimeContext) -> LiaRuntimeContext:
    """The run's context, told who the person is (ADR-412).

    Read for each run on a short session of its own, closed before any model call, and
    carried by the context alone, never by the graph state: the checkpoints are not
    encrypted, while the phone number is encrypted at rest in ``users``.

    Args:
        context: The run's context.

    Returns:
        The same context, its ``owner_identity`` read from the account.
    """
    return replace(context, owner_identity=await load_owner_identity(context.user_id))
