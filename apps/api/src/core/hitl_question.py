"""A pending question, read the way the HITL interactions write it: its kind, its drafts, and
until when what it asks can be confirmed.

Dependency-free: a channel, a person's own device and the agents all read a pending question, and
none may depend on another for it (coupling ratchet F009). Which kinds a message may answer is the
agents' own policy (``agents/services/hitl/question_kinds.py``).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final

from src.core.field_names import FIELD_ACTION_REQUESTS, FIELD_TYPE
from src.core.time_parsing import parse_rfc3339

#: The interaction type of a question whose metadata names none.
UNKNOWN_INTERACTION: Final = "unknown"

# What a draft critique's action request carries, as the HITL dispatch writes it
# (``agents/nodes/hitl_dispatch_node._build_draft_critique_payload``).
_DRAFT_TYPE: Final = "draft_type"
_DRAFT_CONTENT: Final = "draft_content"
_BATCH_DRAFTS: Final = "batch_drafts"
_SEQUENCE_DRAFTS: Final = "sequence_drafts"
# Until when an application act can be confirmed, as its envelope writes it
# (``agents/application/draft_models.ApplicationActionDraftContent``).
_EXPIRES_AT: Final = "expires_at"


@dataclass(frozen=True, slots=True)
class AskedDraft:
    """One draft a question asks the person to confirm: its type, and what its card shows."""

    draft_type: str
    content: Mapping[str, Any]


def first_action_request(hitl_metadata: Mapping[str, Any]) -> Mapping[str, Any]:
    """The action request a pending question opens with, where every interaction names itself.

    Args:
        hitl_metadata: A pending question's record, or its stream chunk's metadata.

    Returns:
        ``action_requests[0]``, or an empty mapping when the metadata names none.
    """
    requests = hitl_metadata.get(FIELD_ACTION_REQUESTS)
    first = requests[0] if isinstance(requests, list) and requests else None
    return first if isinstance(first, Mapping) else {}


def interaction_type_of(hitl_metadata: Mapping[str, Any]) -> str:
    """The interaction a pending question is, as the HITL interactions WRITE it.

    Every interaction names itself in its first action request
    (``action_requests[0]["type"]``: ``draft_critique``,
    ``for_each_confirmation``…). A top-level ``type`` was read once and written
    by no interaction, so every question drew Approve / Reject on Telegram — a
    clarification included (review 12).

    Args:
        hitl_metadata: A pending question's record, or its stream chunk's metadata.

    Returns:
        The interaction type, or ``unknown`` when the metadata names none.
    """
    kind = first_action_request(hitl_metadata).get(FIELD_TYPE)
    return kind if isinstance(kind, str) and kind else UNKNOWN_INTERACTION


def _asked(entry: object, default_type: object) -> AskedDraft | None:
    """One draft of a request, or None when the entry names no draft type."""
    if not isinstance(entry, Mapping):
        return None
    draft_type = entry.get(_DRAFT_TYPE) or default_type
    if not isinstance(draft_type, str) or not draft_type:
        return None
    content = entry.get(_DRAFT_CONTENT)
    return AskedDraft(draft_type, content if isinstance(content, Mapping) else {})


def drafts_asked(action_request: Mapping[str, Any]) -> tuple[AskedDraft, ...]:
    """Every draft a question asks the person to confirm now, in order.

    A lot confirmed whole asks every draft of the lot; the first card of a sequence carries
    every draft of the sequence, each later card only its own (ADR-288, ADR-289); a draft
    alone is asked alone. A question that names no draft — a clarification — asks none.

    Args:
        action_request: The question's first action request (:func:`first_action_request`).

    Returns:
        The drafts, each with its type and content (empty when unreadable); an entry that
        names no draft type is none.
    """
    own_type = action_request.get(_DRAFT_TYPE)
    for key in (_BATCH_DRAFTS, _SEQUENCE_DRAFTS):
        entries = action_request.get(key)
        if isinstance(entries, list) and len(entries) > 1:
            listed = (_asked(entry, own_type) for entry in entries)
            return tuple(draft for draft in listed if draft is not None)
    alone = _asked(action_request, None)
    return (alone,) if alone is not None else ()


def confirmable_until(drafts: Iterable[AskedDraft]) -> datetime | None:
    """Until when everything a question asks can still be confirmed.

    An application act states its validity, which its card shows: confirmed later it is
    refused, however long the question itself waits. No other draft states one.

    Args:
        drafts: What the question asks to confirm (:func:`drafts_asked`).

    Returns:
        The earliest validity stated, timezone-aware; None when no draft states a readable
        one.
    """
    stated = (parse_rfc3339(draft.content.get(_EXPIRES_AT)) for draft in drafts)
    return min((instant for instant in stated if instant is not None), default=None)
