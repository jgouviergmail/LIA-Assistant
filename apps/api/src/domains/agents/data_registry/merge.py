"""The one door through which a reading of an item meets an earlier one.

ADR-022 amendment 2026-12-04. A registry is keyed by item: two readings of one
place, event, contact or file land on ONE id, and the later used to replace the
earlier whole. That is right for freshness — the newest reading is what the model
reads and what its read proof describes — and wrong for the CARD when the newer
reading fetched fewer provider fields than the older one (a ``lite`` place search
after the place's details, a ``fields``-narrowed lookup after a full one): the
card lost its photo, its rating or its hours depending only on the order in which
the model listed its calls (production turn of 2026-12-04).

So the newest reading always becomes the item, and its card keeps drawing the
richer reading when all of this holds, each a fact the producers filed:

- both readings declare their ``coverage`` (the provider fields they fetched) and
  the newer one's is a STRICT subset of the older one's — equal or incomparable
  fields leave the newer reading standing whole;
- both belong to the same turn (``meta.turn_id``): a new turn shows what it read;
- both are clean readings of the same effect epoch (``meta.read_epoch``, filed
  beside the read proof): an effect between them makes the older one history.

Nothing is mixed: the card draws ONE reading whole (``CardReading.view``), never a
field of one beside a field of the other, so an absence keeps its meaning (an
omitted ``business_status`` means « operational ») and fields computed together
(a distance and its reference point) stay together. Model projections read
payloads, never ``meta``, so what the model and the proofs see is unchanged.
"""

from __future__ import annotations

import copy
from collections.abc import Collection, Mapping
from typing import Any

from src.domains.agents.data_registry.card_payload import card_payload, card_reading_of
from src.domains.agents.data_registry.models import CardReading, RegistryItem

__all__ = [
    "declared_coverage",
    "merge_registry_items",
    "merge_registry_items_into",
    "settle_registry_item",
    "with_read_epochs",
]

_Reading = tuple[frozenset[str], dict[str, Any]]


def declared_coverage(coverage: Collection[object] | None) -> list[str] | None:
    """The coverage a reading declares: its field names, sorted, or None for none.

    Anything that is not a non-empty name declares nothing, so a producer that
    cannot name its fields falls back to the plain replace semantics.

    Args:
        coverage: What the producer passed (``create_registry_item``).

    Returns:
        The sorted unique names, or None when none remain.
    """
    names = {field for field in coverage or () if isinstance(field, str) and field}
    return sorted(names) or None


def with_read_epochs(registry: Mapping[str, Any], epochs: Mapping[str, str]) -> dict[str, Any]:
    """Each reading that declares its coverage, stamped with its effect epoch.

    Filed where the read proofs are (``plan_proof_scope.read_epochs``): an item
    absent from ``epochs`` is stamped None — not a clean reading — so an empty
    mapping withdraws every epoch of a batch an effect ran beside.

    Args:
        registry: Item id → ``RegistryItem`` or its dump (never mutated).
        epochs: Item id → epoch of its clean reading.

    Returns:
        A new mapping; items that declare no coverage are passed through as is.
    """
    stamped: dict[str, Any] = {}
    for item_id, item in registry.items():
        epoch = epochs.get(item_id)
        if (
            _fields(_meta_field(item, "coverage")) is None
            or _meta_field(item, "read_epoch") == epoch
        ):
            stamped[item_id] = item
        elif isinstance(item, RegistryItem):
            meta = item.meta.model_copy(update={"read_epoch": epoch})
            stamped[item_id] = item.model_copy(update={"meta": meta})
        elif isinstance(item, dict) and isinstance(item.get("meta"), dict):
            stamped[item_id] = {**item, "meta": {**item["meta"], "read_epoch": epoch}}
        else:
            stamped[item_id] = item
    return stamped


def merge_registry_items(
    base: Mapping[str, Any] | None, updates: Mapping[str, Any] | None
) -> dict[str, Any]:
    """A new registry: ``base`` with every update settled against the item it meets.

    Args:
        base: Item id → ``RegistryItem`` or its JSON dump (never mutated).
        updates: The incoming readings, same shapes (never mutated).

    Returns:
        A new mapping, in the order of ``base`` then the new ids of ``updates``.
    """
    merged = dict(base or {})
    merge_registry_items_into(merged, updates)
    return merged


def merge_registry_items_into(target: dict[str, Any], updates: Mapping[str, Any] | None) -> None:
    """Settle ``updates`` into ``target`` in place, for an accumulator others hold.

    Args:
        target: The registry being accumulated (mutated).
        updates: The incoming readings (never mutated).
    """
    for item_id, incoming in (updates or {}).items():
        target[item_id] = settle_registry_item(target.get(item_id), incoming)


def settle_registry_item(current: object, incoming: object) -> object:
    """The incoming reading, carrying the richer reading its card keeps drawing.

    Args:
        current: The item already held under this id, or None.
        incoming: The new reading of the item.

    Returns:
        ``incoming`` itself, or a copy whose ``meta.card_reading`` is the richer
        reading of the same turn and effect epoch.
    """
    if current is None or current is incoming:
        return incoming
    kept = _reading_to_keep(current, incoming)
    return incoming if kept is None else _with_card_reading(incoming, kept)


def _meta_field(item: object, name: str) -> object:
    """One ``meta`` field of an item, whether a ``RegistryItem`` or its dump."""
    if isinstance(item, dict):
        meta = item.get("meta")
        return meta.get(name) if isinstance(meta, dict) else None
    meta = getattr(item, "meta", None)
    return getattr(meta, name, None) if meta is not None else None


def _fields(value: object) -> frozenset[str] | None:
    """A declared coverage as a set; an empty or malformed one declares nothing."""
    if not isinstance(value, list | tuple | set | frozenset):
        return None
    fields = frozenset(field for field in value if isinstance(field, str) and field)
    return fields or None


def _drawn_reading(item: object) -> _Reading | None:
    """The reading an item's card draws: its kept richer reading, else its own."""
    kept = card_reading_of(item)
    if kept is not None:
        fields = _fields(kept.coverage)
        return (fields, kept.view) if fields is not None else None
    fields = _fields(_meta_field(item, "coverage"))
    view = card_payload(item) if fields is not None else None
    return (fields, view) if fields is not None and view is not None else None


def _same_turn_and_epoch(current: object, incoming: object) -> bool:
    """Both readings were made in one turn, with no admitted effect between them."""
    turn = _meta_field(current, "turn_id")
    epoch = _meta_field(current, "read_epoch")
    return (
        isinstance(turn, int)
        and not isinstance(turn, bool)
        and turn == _meta_field(incoming, "turn_id")
        and isinstance(epoch, str)
        and bool(epoch)
        and epoch == _meta_field(incoming, "read_epoch")
    )


def _reading_to_keep(current: object, incoming: object) -> _Reading | None:
    """The current card reading when the incoming one fetched strictly fewer fields."""
    if not _same_turn_and_epoch(current, incoming):
        return None
    richer = _drawn_reading(current)
    newer = _drawn_reading(incoming)
    if richer is None or newer is None:
        return None
    return richer if newer[0] < richer[0] else None


def _with_card_reading(incoming: object, kept: _Reading) -> object:
    """A copy of ``incoming`` whose card draws ``kept``; the inputs stay untouched."""
    fields, view = kept
    reading = CardReading(coverage=sorted(fields), view=copy.deepcopy(view))
    if isinstance(incoming, RegistryItem):
        meta = incoming.meta.model_copy(update={"card_reading": reading})
        return incoming.model_copy(update={"meta": meta})
    if isinstance(incoming, dict) and isinstance(incoming.get("meta"), dict):
        meta_dump = {**incoming["meta"], "card_reading": reading.model_dump(mode="json")}
        return {**incoming, "meta": meta_dump}
    return incoming
