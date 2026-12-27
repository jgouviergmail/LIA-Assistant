"""Put a discussion back where a run found it.

A work is done in the person's own discussion, so that what it tells can be answered there.
Its request, what it read and its closing words then stay in the thread, and every later turn
reads them, whether the person ever saw them or not. A work left unsaid takes its turn back:
the person goes on from what they know. A run leaves its mark in two places, and both go back.

**The thread**, whole, never its messages alone. A long reading pushes older messages out of it
(``add_messages_with_truncate``), and a turn also leaves what it showed, what it resolved and
which turn it was. The library's own copy of a checkpoint does it: the thread's latest state is
again the one the run started from, and what the run wrote stays on a branch nobody reads, as a
turn's overflow replay already leaves its refused attempt.

**The tool contexts**, what « answer them » and « the second one » name there: a pronoun reads
the last item opened (``context_resolution_service``), and a work opens items too.

Both functions are called while the run still owns its discussion: outside a run nothing may
write a thread (``runtime_persistence.runtime_write_connection``). The thread goes first, its
write being the one a run that lost its discussion is refused: nothing else then moves.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from langgraph._internal._constants import CONFIG_KEY_CHECKPOINT_ID

from src.core.constants import CONVERSATION_CLEANUP_PAGE_SIZE
from src.core.conversation_target import ConversationRef
from src.domains.conversations.runtime_identity import checkpoint_config

#: Where the store keeps an entry: its namespace, then its key.
type _Place = tuple[tuple[str, ...], str]


@dataclass(frozen=True, slots=True)
class DiscussionMark:
    """Where a discussion stood before a run.

    Attributes:
        target: The discussion.
        checkpoint_id: The checkpoint its next turn would have read; None for a discussion
            nothing was said in since its last reset.
        contexts: Its tool contexts, each by the place the store keeps it at.
    """

    target: ConversationRef
    checkpoint_id: str | None
    contexts: Mapping[_Place, dict[str, Any]]


async def built_graph() -> Any:
    """The graph the turns of this process run on, with its saver and its store."""
    from src.domains.agents.api.service import AgentService

    service = AgentService()
    await service._ensure_graph_built()
    return service.graph


async def mark_of(graph: Any, target: ConversationRef) -> DiscussionMark:
    """Where a discussion stands now.

    Args:
        graph: The compiled graph.
        target: The discussion.
    """
    state = await graph.aget_state(checkpoint_config(target))
    held = (state.config or {}).get("configurable") or {}
    contexts = await _contexts_of(graph.store, target)
    return DiscussionMark(target, held.get(CONFIG_KEY_CHECKPOINT_ID), contexts)


async def put_back(graph: Any, mark: DiscussionMark) -> None:
    """Make a marked discussion again what it was; one that held nothing holds nothing.

    Args:
        graph: The compiled graph.
        mark: Where the discussion stood.
    """
    if mark.checkpoint_id is None:
        await graph.checkpointer.adelete_thread(str(mark.target.runtime_id))
    else:
        config = checkpoint_config(mark.target)
        config["configurable"][CONFIG_KEY_CHECKPOINT_ID] = mark.checkpoint_id
        await graph.aupdate_state(config, None, as_node="__copy__")

    left = await _contexts_of(graph.store, mark.target)
    for place in left.keys() - mark.contexts.keys():
        await graph.store.adelete(*place)
    for place, value in mark.contexts.items():
        if left.get(place) != value:
            await graph.store.aput(*place, value, index=False)


async def _contexts_of(store: Any, target: ConversationRef) -> dict[_Place, dict[str, Any]]:
    """Every tool context a discussion holds, page after page."""
    prefix = (str(target.owner_id), str(target.runtime_id), "context")
    held: dict[_Place, dict[str, Any]] = {}
    read = 0
    while page := await store.asearch(prefix, limit=CONVERSATION_CLEANUP_PAGE_SIZE, offset=read):
        held.update({(one.namespace, one.key): one.value for one in page})
        read += len(page)
    return held
