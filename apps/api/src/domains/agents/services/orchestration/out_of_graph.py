"""A row the graph never wrote, as the next turn reads it.

Two families of rows reach the conversation outside a turn and are injected
into the graph state before the next one: a proactive notification (an
``assistant`` row LIA sent on its own initiative) and, since ADR-299, a
voice-only exchange of a live session (``live_turn``, EITHER role). One
function turns a stored row into the message the graph reads; the repository's
predicate says which rows qualify.
"""

from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage

from src.core.constants import LIVE_TURN_MESSAGE_TYPE, PROACTIVE_DISCUSSION_MESSAGE_TYPE
from src.infrastructure.llm.message_view import MODEL_VIEW_KEY, WRITTEN_AT_KEY


def out_of_graph_message(row: Any) -> BaseMessage:
    """The graph message of an archived row injected before the next turn.

    Args:
        row: A ``ConversationMessage`` (``role``, ``content``,
            ``message_metadata``, ``created_at``).

    Returns:
        A ``HumanMessage`` for the person's own spoken words, an ``AIMessage``
        otherwise — each carrying the marker the response node reads.
    """
    # Characterised: no metadata reads as "", a metadata without a type as
    # "proactive" — the values the response node has always seen.
    metadata_type = ""
    if row.message_metadata and isinstance(row.message_metadata, dict):
        metadata_type = str(row.message_metadata.get("type", "proactive"))
    original_created_at = row.created_at.isoformat() if row.created_at else None
    if metadata_type == PROACTIVE_DISCUSSION_MESSAGE_TYPE:
        return AIMessage(
            id=str(row.id),
            content=row.content,
            additional_kwargs={
                "proactive_discussion": True,
                "discussion_id": row.message_metadata.get("discussion_id"),
                WRITTEN_AT_KEY: original_created_at,
            },
        )
    if metadata_type == LIVE_TURN_MESSAGE_TYPE:
        kwargs = {"live_turn": True, WRITTEN_AT_KEY: original_created_at}
        if row.role == "user":
            return HumanMessage(content=row.content, additional_kwargs=kwargs)
        return AIMessage(content=row.content, additional_kwargs=kwargs)
    proactive: dict[str, Any] = {
        "proactive_notification": True,
        "proactive_type": metadata_type,
        WRITTEN_AT_KEY: original_created_at,
    }
    # A row archived with a model view (an operations run's late answer, ADR-408)
    # is read by the model through it: the person was shown the whole content,
    # the model reads its bounded account.
    view = row.message_metadata.get(MODEL_VIEW_KEY) if metadata_type else None
    if isinstance(view, dict):
        proactive[MODEL_VIEW_KEY] = view
    return AIMessage(content=row.content, additional_kwargs=proactive)


__all__ = ["out_of_graph_message"]
