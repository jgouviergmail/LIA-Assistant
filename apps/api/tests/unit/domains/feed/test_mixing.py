"""The feed's order: the most recently added first, the kinds mixed within a batch (ADR-422)."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime, timedelta

import pytest

from src.domains.feed.constants import FeedKind
from src.domains.feed.mixing import order_cards
from src.domains.feed.schemas import FeedCard

pytestmark = pytest.mark.unit

_T0 = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)


def _card(
    kind: FeedKind, key: str, added: datetime = _T0, occurred: datetime | None = None
) -> FeedCard:
    return FeedCard(
        kind=kind, item_key=key, title=key, added_at=added, occurred_at=occurred or added
    )


def _neighbours(cards: list[FeedCard]) -> int:
    return sum(1 for left, right in zip(cards, cards[1:], strict=False) if left.kind is right.kind)


def test_the_order_keeps_every_card_and_never_goes_back_in_time() -> None:
    earlier = _T0 - timedelta(hours=1)
    cards = [
        _card(FeedKind.NEWS, "n1", earlier),
        _card(FeedKind.SMS, "s1"),
        _card(FeedKind.NEWS, "n2"),
        _card(FeedKind.EMAIL, "e1", earlier),
    ]
    ordered = order_cards(cards)
    assert Counter(card.item_key for card in ordered) == Counter(card.item_key for card in cards)
    added = [card.added_at for card in ordered]
    assert added == sorted(added, reverse=True)


def test_two_kinds_of_equal_size_never_touch() -> None:
    cards = [_card(FeedKind.NEWS, f"n{index}") for index in range(3)] + [
        _card(FeedKind.SMS, f"s{index}") for index in range(3)
    ]
    assert _neighbours(order_cards(cards)) == 0


def test_a_dominant_kind_is_spread_as_well_as_it_can() -> None:
    cards = [_card(FeedKind.NEWS, f"n{index}") for index in range(5)] + [_card(FeedKind.SMS, "s0")]
    ordered = order_cards(cards)
    # Six cards, five of one kind: the single other card splits the run once at best.
    assert _neighbours(ordered) == 3
    assert ordered[0].kind is FeedKind.NEWS  # the most numerous kind leads


def test_within_a_kind_the_newest_item_comes_first() -> None:
    cards = [
        _card(FeedKind.NEWS, "old", occurred=_T0 - timedelta(days=2)),
        _card(FeedKind.NEWS, "new", occurred=_T0 - timedelta(hours=1)),
    ]
    assert [card.item_key for card in order_cards(cards)] == ["new", "old"]


def test_a_new_batch_avoids_repeating_the_kind_the_previous_one_ended_with() -> None:
    # The newest batch is mixed first; the next batch then opens with a kind that differs
    # from the one the newest batch ended with, when it has one.
    newest = [_card(FeedKind.NEWS, "n0"), _card(FeedKind.SMS, "s0"), _card(FeedKind.NEWS, "n1")]
    older_at = _T0 - timedelta(minutes=15)
    older = [_card(FeedKind.NEWS, "n2", older_at), _card(FeedKind.EMAIL, "e0", older_at)]
    ordered = order_cards(newest + older)
    assert [card.item_key for card in ordered][:3] == ["n0", "s0", "n1"]
    assert ordered[3].kind is FeedKind.EMAIL


def test_the_same_cards_always_come_out_in_the_same_order() -> None:
    cards = [
        _card(kind, f"{kind.value}{index}")
        for kind in (FeedKind.NEWS, FeedKind.SMS, FeedKind.EVENT)
        for index in range(3)
    ]
    assert order_cards(cards) == order_cards(list(reversed(cards)))


def test_an_item_without_its_own_instant_comes_after_its_kind_s_dated_ones() -> None:
    cards = [
        FeedCard(kind=FeedKind.HEALTH, item_key="undated", title="u", added_at=_T0),
        _card(FeedKind.HEALTH, "dated", occurred=_T0 - timedelta(days=1)),
    ]
    assert [card.item_key for card in order_cards(cards)] == ["dated", "undated"]
