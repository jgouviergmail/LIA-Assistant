"""Where a browser task's addresses come from (ADR-059 amendment (k)).

An address is a place anyone may know, or a key. A link to confirm a registration, to
unsubscribe, to accept an invitation carries the authority of whoever holds it — and LIA
holds it when it reads the person's mail. Now that a form which carries nothing of the person
is sent without a question, such a link would be acted on unseen: the page it opens asks
nothing but a click. So the browser is told which of a task's addresses came from the
person's own records (``data_registry/record_reach.py``), and acts under their account where
those lead (``infrastructure/browser/stakes.py``): a read passes, anything else asks.

An address the person wrote themselves in their request is theirs to open as they said; one
the model read on the public web, or composed, is nobody's key.

The engines put the records a tool call can draw on in reach (:func:`records_in_reach`): the
registry lives in the graph's state, which no tool sees (ADR-231).
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar

from src.domains.agents.data_registry.record_reach import is_personal
from src.infrastructure.browser.stakes import address_key

#: An address as a text states it, up to what cannot be part of one.
_ADDRESS = re.compile(r"https?://[^\s<>\"'\])}]+", re.IGNORECASE)
#: What ends a sentence, not an address.
_TRAILING = ".,;:!?"

_records: ContextVar[Mapping[str, object] | None] = ContextVar(
    "browser_records_in_reach", default=None
)


@contextmanager
def records_in_reach(registry: Mapping[str, object] | None) -> Iterator[None]:
    """Put the registry items a tool call can draw on in its reach, for its duration.

    Args:
        registry: The items the turn holds (the thread's, and what its earlier steps read),
            each a ``RegistryItem`` or the dict a checkpoint restored.
    """
    token = _records.set(registry)
    try:
        yield
    finally:
        _records.reset(token)


def _keys_in(text: str) -> set[str]:
    """The keys (``address_key``) of the addresses a text states."""
    return {address_key(found.rstrip(_TRAILING)) for found in _ADDRESS.findall(text)} - {""}


def _texts(payload: object) -> Iterator[str]:
    """Every text of a payload, however deep."""
    pending = [payload]
    while pending:
        node = pending.pop()
        if isinstance(node, str):
            yield node
        elif isinstance(node, Mapping):
            pending.extend(node.values())
        elif isinstance(node, list | tuple):
            pending.extend(node)


def _personal_keys(registry: Mapping[str, object]) -> set[str]:
    """The keys of every address the person's own records state."""
    keys: set[str] = set()
    for item in registry.values():
        shaped = item if isinstance(item, Mapping) else getattr(item, "__dict__", {})
        if is_personal(shaped.get("type")):
            for text in _texts(shaped.get("payload")):
                keys |= _keys_in(text)
    return keys


def private_addresses(task: str, asked: str) -> frozenset[str]:
    """The task's addresses that came from the person's own records.

    Args:
        task: The browsing task as the model wrote it.
        asked: The person's own words for this turn: an address they wrote is not counted.

    Returns:
        Their keys (``stakes.address_key``); empty when the task names no address, when
        every address is one the person wrote, or when no record in reach states them.
    """
    candidates = _keys_in(task) - _keys_in(asked)
    registry = _records.get()
    if not candidates or not registry:
        return frozenset()
    return frozenset(candidates & _personal_keys(registry))


__all__ = ["private_addresses", "records_in_reach"]
