"""The order ``items[N]`` addresses registry cards in — one reading for every reader.

A plan may name a card by its position in the turn's registry (``items[0].x``, a
fallback the planner writes when it has no step to read). The reference resolver
reads the value there, and the semantic guard judges the field of that same card
(ADR-335 amendment 2026-12-06): both must count the same way, so both read here.
"""

from collections.abc import Mapping
from contextlib import suppress
from typing import Any


def _as_mapping(item: object) -> Mapping[str, Any]:
    if isinstance(item, Mapping):
        return item
    dump = getattr(item, "model_dump", None)
    dumped = dump(mode="python") if callable(dump) else None
    return dumped if isinstance(dumped, Mapping) else {}


def registry_items_in_order(registry: Mapping[str, object]) -> list[Mapping[str, Any]]:
    """The registry's cards, oldest first: the order ``items[N]`` addresses them in.

    Args:
        registry: Registry id → card (a mapping or a ``RegistryItem``).

    Returns:
        The cards as mappings, sorted by their meta timestamp; insertion order when
        a timestamp cannot be compared.
    """
    items = [_as_mapping(item) for item in registry.values()]
    # An unreadable timestamp keeps insertion order rather than losing the list.
    with suppress(TypeError, AttributeError):
        items.sort(key=lambda item: item.get("meta", {}).get("timestamp", ""))
    return items
