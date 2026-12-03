"""What an effect's label names when its call carries only an id (ADR-367).

« Reply to Marc's email » saves a reply draft whose call names the message by
its provider id; « mark the dentist task done » completes a task by its id.
The label — built at CLAIM time, the only moment the arguments exist, and
sealed into the ledger chain as built (ADR-263) — could then only say « a
reply draft was saved »: nobody could see WHICH message it answered, which is
exactly how the incident of 2026-10-29 stayed invisible in the register.

Whoever runs the tools publishes the items the turn can name — the registry:
what the person was shown and what this turn fetched — for the length of the
call (:func:`publishing_label_items`); a label builder reads, for an id the
call carries, the words that item was shown with (:func:`item_title`). A
ContextVar, set per call: parallel steps run in tasks of their own, so each
reads what its own executor published.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Final

__all__ = ["item_title", "publishing_label_items"]

_ITEMS: ContextVar[Mapping[str, Any] | None] = ContextVar("effect_label_items", default=None)

#: The fields a payload carries a provider id under.
_ID_FIELDS: Final = (
    "id",
    "message_id",
    "task_id",
    "event_id",
    "file_id",
    "resource_name",
    "mailbox_draft_id",
)
#: The fields that name an item for a reader — the first carried wins.
_NAME_FIELDS: Final = ("subject", "title", "summary", "name")


@contextmanager
def publishing_label_items(registry: Mapping[str, Any] | None) -> Iterator[None]:
    """Publish the turn's registry to the labels built during one tool call.

    Args:
        registry: Registry id → ``RegistryItem`` or its checkpointed dict.

    Yields:
        Nothing; the items are published until the block ends.
    """
    token = _ITEMS.set(registry or None)
    try:
        yield
    finally:
        _ITEMS.reset(token)


def _payload(item: Any) -> Mapping[str, Any] | None:
    payload = item.get("payload") if isinstance(item, Mapping) else getattr(item, "payload", None)
    return payload if isinstance(payload, Mapping) else None


def _is_id(identifier: object, *, numbered: bool) -> bool:
    """Whether a call's value can designate an item.

    A non-empty string always; a number only under a named field — and never a
    flag, which Python reads as one (``True == 1``).
    """
    if isinstance(identifier, str):
        return bool(identifier)
    return numbered and isinstance(identifier, int) and not isinstance(identifier, bool)


def _carriers(payload: Mapping[str, Any], *, inside: bool) -> Iterator[Mapping[str, Any]]:
    """What may carry the id: the payload, then what it holds inside.

    ``inside`` is the numbered lookup's alone: a broadcast holds the film it airs
    (``payload["film"]``), named by the film's own title, never the programme's.
    """
    yield payload
    if inside:
        yield from (value for value in payload.values() if isinstance(value, Mapping))


def _name_of(carrier: Mapping[str, Any]) -> str | None:
    """The first field that names an item for a reader."""
    for name_field in _NAME_FIELDS:
        name = carrier.get(name_field)
        if isinstance(name, str) and name.strip():
            return name
    return None


def item_title(
    identifier: object,
    *,
    field: str | None = None,
    matches: Callable[[Mapping[str, object]], bool] | None = None,
) -> str | None:
    """The words a published item designated by a provider id was shown with.

    Args:
        identifier: The id a tool call carries (a message id, a task id…).
        field: The one payload field the id lives under, for a call that carries
            a provider's NUMBER (a film's ``tmdb_id``): matched against every id
            field, a bare number would name whichever item of another kind
            carries it. Looked up in each item and in what the item holds
            inside. Without it, only a string is an id, read on the item alone.
        matches: Optional namespace predicate applied to the carrier of a matched id.

    Returns:
        The item's subject, title, summary or name; None when nothing
        published carries that id (the label then shows what it had).
    """
    items = _ITEMS.get()
    if not items or not _is_id(identifier, numbered=field is not None):
        return None
    id_fields = _ID_FIELDS if field is None else (field,)
    for item in items.values():
        payload = _payload(item)
        if payload is None:
            continue
        for carrier in _carriers(payload, inside=field is not None):
            if all(carrier.get(id_field) != identifier for id_field in id_fields):
                continue
            if matches is not None and not matches(carrier):
                continue
            if (name := _name_of(carrier)) is not None:
                return name
    return None
