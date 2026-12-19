"""The feed's order: the most recently added first, the kinds mixed (ADR-422, owner 2026-12-14).

Cards added by the same update share their instant: within such a batch any order keeps the
chronology true, so the batch is MIXED — greedily, the kind with the most cards left that
differs from the card placed just before (the previous batch's last card included), which
leaves no two neighbours of one kind whenever that is possible and spreads a dominant kind
otherwise. Ties fall on ``FeedKind``'s declaration order; within a kind, the item's own instant,
newest first (an undated item last), then its key. Pure and deterministic: the same cards always
come out in the same order, whatever order they came in.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from datetime import datetime
from typing import Final

from src.domains.feed.constants import FeedKind
from src.domains.feed.schemas import FeedCard

_RANK: Final[dict[FeedKind, int]] = {kind: index for index, kind in enumerate(FeedKind)}


def _within_kind(card: FeedCard) -> tuple[bool, float, str]:
    """A kind's own order: dated before undated, newest first, then by key."""
    instant = card.occurred_at
    return (instant is None, -instant.timestamp() if instant else 0.0, card.item_key)


def _mix(batch: Sequence[FeedCard], previous: FeedKind | None) -> list[FeedCard]:
    """One batch's cards, no two neighbours of one kind when that can be helped."""
    pools: dict[FeedKind, deque[FeedCard]] = {}
    for card in sorted(batch, key=_within_kind):
        pools.setdefault(card.kind, deque()).append(card)
    mixed: list[FeedCard] = []
    last = previous
    while pools:
        candidates = [kind for kind in pools if kind is not last] or list(pools)
        kind = min(candidates, key=lambda candidate: (-len(pools[candidate]), _RANK[candidate]))
        mixed.append(pools[kind].popleft())
        last = kind
        if not pools[kind]:
            del pools[kind]
    return mixed


def order_cards(cards: Sequence[FeedCard]) -> list[FeedCard]:
    """The feed's cards in the order the person reads them.

    Args:
        cards: The cards to show, in any order.

    Returns:
        The cards, the most recently added batch first, each batch mixed by kind.
    """
    batches: dict[datetime, list[FeedCard]] = {}
    for card in cards:
        batches.setdefault(card.added_at, []).append(card)
    ordered: list[FeedCard] = []
    previous: FeedKind | None = None
    for added_at in sorted(batches, reverse=True):
        mixed = _mix(batches[added_at], previous)
        ordered.extend(mixed)
        previous = mixed[-1].kind
    return ordered
