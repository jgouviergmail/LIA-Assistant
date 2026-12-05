"""
Data Registry State Management.

Provides LangGraph-compatible reducers and utilities for managing the data registry
within the agent state. Follows LangGraph v1.0 best practices for state mutations.

Architecture:
- merge_registry: Reducer that properly merges registry updates (last-write-wins)
- RegistryField: Type alias with reducer annotation for MessagesState
- Utilities for filtering, expiration, and SSE serialization

LangGraph v1.0 Compliance:
- Reducers are pure functions: (current, update) -> merged
- No side effects in reducers
- Proper handling of None values
- Compatible with PostgresCheckpointer persistence

Usage:
    from src.domains.agents.data_registry import RegistryField, merge_registry

    class MyAgentState(TypedDict):
        registry: RegistryField
        # other fields...

    # In node:
    return {"registry": {"contact_abc": new_item}}
    # Will be merged with existing registry via merge_registry reducer

Created: 2025-11-27
"""

from contextlib import suppress
from datetime import UTC, datetime
from typing import Annotated, Any

from src.domains.agents.data_registry.merge import merge_registry_items
from src.domains.agents.data_registry.models import RegistryItem

# Epoch used as sort fallback when timestamp is missing or unreadable
_EPOCH_DATETIME = datetime(1970, 1, 1, tzinfo=UTC)


def _stamped(item: Any, turn_id: int) -> Any:
    """One item dated by ``turn_id`` unless it already is; never mutated."""
    if isinstance(item, RegistryItem):
        if item.meta.turn_id is not None:
            return item
        return item.model_copy(update={"meta": item.meta.model_copy(update={"turn_id": turn_id})})
    if isinstance(item, dict):
        meta = item.get("meta")
        if isinstance(meta, dict) and meta.get("turn_id") is None:
            return {**item, "meta": {**meta, "turn_id": turn_id}}
    return item


def stamped_with_turn(registry: dict[str, Any], turn_id: int | None) -> dict[str, Any]:
    """The registry items, each carrying the turn whose answer showed it (ADR-367).

    A description (« Marc's email ») designates what an ANSWER showed, so an
    item must say which turn produced it. The pipeline's executor stamps
    ``meta.turn_id``; the ReAct loop merged its items without, so nothing
    could tell which answer showed them. An item already dated keeps its turn
    (a read served again); the input is never mutated.

    Args:
        registry: Item id → ``RegistryItem`` or its checkpointed dict.
        turn_id: The turn producing them; None leaves the items as they are.

    Returns:
        A new mapping of the dated items.
    """
    if turn_id is None:
        return dict(registry)
    return {key: _stamped(item, turn_id) for key, item in registry.items()}


def registry_as_dicts(registry: dict[str, Any] | None) -> dict[str, Any]:
    """The state's registry as the plan executor reads it: every item a dict.

    The state holds ``RegistryItem`` objects or their checkpointed dicts
    depending on the pipeline stage (``merge_registry``); the executor resolves
    ``items[N].field`` on dicts only. Read by the first pass and by the resume
    (spec 2026-10-29 D7), so both hand the executor the same registry.

    Args:
        registry: Item id → ``RegistryItem``, its dict, or a bare payload.

    Returns:
        A new mapping of dicts; a bare payload is wrapped as ``{"payload": ...}``.
    """
    items: dict[str, Any] = {}
    for item_id, item in (registry or {}).items():
        if hasattr(item, "model_dump"):
            items[item_id] = item.model_dump()
        elif isinstance(item, dict):
            items[item_id] = item
        else:
            items[item_id] = {"payload": item}
    return items


def _get_item_timestamp(item: RegistryItem | dict) -> datetime:
    """Extract timestamp from a RegistryItem or its serialized dict form.

    Items in the registry may be Pydantic ``RegistryItem`` objects (when stored
    directly by a node) **or** plain dicts (after ``model_dump(mode="json")`` in
    ``_execute_tool``).  The LRU eviction sort needs to handle both, so the
    return value is normalized to an aware UTC ``datetime`` in every case
    (mixing ``datetime`` and ISO strings makes ``sorted()`` raise TypeError).
    """
    raw: Any = None
    if hasattr(item, "meta"):
        # Pydantic RegistryItem → .meta.timestamp (datetime)
        raw = item.meta.timestamp
    elif isinstance(item, dict):
        meta = item.get("meta")
        if isinstance(meta, dict):
            raw = meta.get("timestamp")

    if isinstance(raw, datetime):
        return raw if raw.tzinfo is not None else raw.replace(tzinfo=UTC)
    if isinstance(raw, str):
        try:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return _EPOCH_DATETIME
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
    return _EPOCH_DATETIME


def merge_registry(
    current: dict[str, RegistryItem] | None,
    updates: dict[str, RegistryItem] | None,
) -> dict[str, RegistryItem]:
    """
    LangGraph reducer for merging registry updates with LRU eviction.

    The newest reading of an item becomes the item (what the model reads and
    what its proof describes); through the one merge door
    (``data_registry/merge.py``, ADR-022 amendment 2026-12-04) its card keeps
    drawing a richer reading of the same turn and effect epoch when the newer
    one fetched strictly fewer provider fields.

    LRU Eviction (Sprint 17.3):
    When registry exceeds REGISTRY_MAX_ITEMS, oldest items (by meta.timestamp)
    are evicted to prevent unbounded memory growth. This is critical for
    long-running conversations with many tool results.

    LangGraph Reducer Contract:
    - Takes (current_value, new_value) as arguments
    - Returns merged result
    - Must be pure (no side effects)
    - Must handle None values gracefully

    Args:
        current: Current registry state (may be None on first call)
        updates: New registry items to add/update (may be None)

    Returns:
        Merged registry dict with all items (capped at REGISTRY_MAX_ITEMS)

    Example:
        # In state definition
        class MyState(TypedDict):
            registry: Annotated[dict[str, RegistryItem], merge_registry]

        # In node
        return {"registry": {"contact_abc": new_item}}
        # Result: existing items + new_item (the newest reading of an ID wins)
        # If over limit, oldest items by timestamp are evicted
    """
    from src.core.config import get_settings

    if current is None:
        current = {}
    if updates is None:
        return current

    # Get registry max items from settings (configurable via REGISTRY_MAX_ITEMS env var)
    registry_max_items = get_settings().registry_max_items

    # The one merge door: the newest reading wins, its card keeps the richer one.
    merged = merge_registry_items(current, updates)

    # LRU eviction: if over limit, keep only most recent items
    if len(merged) > registry_max_items:
        # Sort by timestamp (most recent first) and keep newest items.
        # Items may be RegistryItem objects (.meta.timestamp) or serialized
        # dicts (["meta"]["timestamp"]) depending on the pipeline stage.
        sorted_items = sorted(
            merged.items(),
            key=lambda x: _get_item_timestamp(x[1]),
            reverse=True,
        )
        # Keep only registry_max_items most recent items
        merged = dict(sorted_items[:registry_max_items])

    # Dashboard 14: track per-thread registry size via the LangGraph reducer.
    # The reducer has no access to thread_id, so we aggregate with a single
    # "aggregated" label value to avoid cardinality explosion. The existing
    # metric declaration uses `[thread_id]`, which is a cardinality risk we
    # mitigate by always passing "aggregated".
    with suppress(Exception):
        from src.infrastructure.observability.metrics_registry import registry_size

        registry_size.labels(thread_id="aggregated").set(len(merged))

    return merged


def clear_registry_expired(
    registry: dict[str, RegistryItem],
    max_age_seconds: int = 3600,
) -> dict[str, RegistryItem]:
    """
    Remove expired items from registry based on TTL.

    This is NOT a reducer - it's a utility function to be called
    periodically or at conversation boundaries for cache cleanup.

    Expiration logic:
    1. If item has explicit ttl_seconds, use that
    2. Otherwise, use max_age_seconds as default TTL
    3. Items without timestamp are kept (defensive)

    Args:
        registry: Current registry dict
        max_age_seconds: Maximum age for items without explicit TTL (default: 1 hour)

    Returns:
        Registry with expired items removed

    Usage:
        # At conversation end or periodically
        cleaned = clear_registry_expired(state["registry"], max_age_seconds=1800)
    """
    from datetime import UTC, datetime

    now = datetime.now(UTC)
    result = {}
    expired_by_type: dict[str, int] = {}

    for item_id, item in registry.items():
        # Items may be RegistryItem objects or serialized dicts
        if hasattr(item, "meta"):
            meta = item.meta
            timestamp = meta.timestamp
            ttl = meta.ttl_seconds
        elif isinstance(item, dict) and isinstance(item.get("meta"), dict):
            meta_dict = item["meta"]
            ts_raw = meta_dict.get("timestamp")
            # Parse ISO string to datetime for comparison
            if isinstance(ts_raw, str):
                try:
                    from datetime import datetime as dt_cls

                    timestamp = dt_cls.fromisoformat(ts_raw.replace("Z", "+00:00"))
                except ValueError, TypeError:
                    result[item_id] = item
                    continue
            else:
                timestamp = ts_raw
            ttl = meta_dict.get("ttl_seconds")
        else:
            # Defensive: keep items with unreadable meta
            result[item_id] = item
            continue

        # Helper to extract type for the expired counter (bounded: CONTACT, EMAIL, etc.)
        if hasattr(item, "type"):
            _item_type = str(getattr(item, "type", "unknown"))
        elif isinstance(item, dict):
            _item_type = str(item.get("type", "unknown"))
        else:
            _item_type = "unknown"

        # Check explicit TTL first
        if ttl is not None:
            age = (now - timestamp).total_seconds()
            if age < ttl:
                result[item_id] = item
            else:
                expired_by_type[_item_type] = expired_by_type.get(_item_type, 0) + 1
        # Check max age for items without TTL
        else:
            age = (now - timestamp).total_seconds()
            if age < max_age_seconds:
                result[item_id] = item
            else:
                expired_by_type[_item_type] = expired_by_type.get(_item_type, 0) + 1

    # Dashboard 14 "Expired Items" panel
    if expired_by_type:
        with suppress(Exception):
            from src.infrastructure.observability.metrics_registry import (
                registry_expired_total,
            )

            for _type, _count in expired_by_type.items():
                registry_expired_total.labels(type=_type).inc(_count)

    return result


def get_registry_items_by_type(
    registry: dict[str, RegistryItem],
    item_type: str,
) -> list[RegistryItem]:
    """
    Filter registry items by type.

    Useful for extracting all items of a specific domain
    (e.g., all contacts, all emails).

    Args:
        registry: Current registry dict
        item_type: Type to filter by (e.g., "CONTACT", "EMAIL", "EVENT")

    Returns:
        List of matching RegistryItems (preserves order)

    Example:
        contacts = get_registry_items_by_type(registry, "CONTACT")
        emails = get_registry_items_by_type(registry, "EMAIL")
    """
    result = []
    for item in registry.values():
        if hasattr(item, "type") and hasattr(item.type, "value"):
            if item.type.value == item_type:
                result.append(item)
        elif isinstance(item, dict) and item.get("type") == item_type:
            result.append(item)
    return result


def serialize_registry_for_sse(
    registry_updates: dict[str, RegistryItem],
) -> list[dict[str, Any]]:
    """
    Serialize registry updates for SSE transmission.

    Converts RegistryItem objects to dicts suitable for JSON serialization
    in SSE events. Uses Pydantic's mode="json" for proper datetime handling.

    Args:
        registry_updates: Dict of registry items to serialize

    Returns:
        List of serialized item dicts ready for SSE transmission

    Output format:
        [
            {
                "id": "contact_abc123",
                "type": "CONTACT",
                "payload": {...},
                "meta": {
                    "source": "google_contacts",
                    "domain": "contacts",
                    "timestamp": "2025-11-27T10:30:00Z",
                    ...
                }
            }
        ]

    Note:
        Uses mode="json" to ensure datetime objects are serialized as ISO strings,
        avoiding "Object of type datetime is not JSON serializable" errors.
    """
    return [item.model_dump(mode="json") for item in registry_updates.values()]


# Type alias for the registry field with its reducer
# Use this in MessagesState definition for proper LangGraph integration
RegistryField = Annotated[dict[str, RegistryItem], merge_registry]
