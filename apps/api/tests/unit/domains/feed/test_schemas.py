"""The feed's wire shapes and a source's answer (ADR-422)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.domains.feed.constants import FEED_ITEM_KEY_MAX_LENGTH, FeedKind
from src.domains.feed.schemas import FeedCardDraft, FeedEntryRef, FeedSeenRequest
from src.domains.feed.sources.base import SourceResult, capped

pytestmark = pytest.mark.unit


def _draft(key: str) -> FeedCardDraft:
    return FeedCardDraft(kind=FeedKind.NEWS, item_key=key, title=f"title {key}")


def test_a_key_longer_than_its_bound_is_refused_everywhere() -> None:
    too_long = "k" * (FEED_ITEM_KEY_MAX_LENGTH + 1)
    with pytest.raises(ValidationError):
        _draft(too_long)
    with pytest.raises(ValidationError):
        FeedEntryRef(kind=FeedKind.NEWS, item_key=too_long)
    with pytest.raises(ValidationError):
        FeedEntryRef(kind=FeedKind.NEWS, item_key="")


def test_a_reference_names_a_known_kind_and_nothing_else() -> None:
    with pytest.raises(ValidationError):
        FeedEntryRef.model_validate({"kind": "gone", "item_key": "1"})
    with pytest.raises(ValidationError):
        FeedEntryRef.model_validate({"kind": "news", "item_key": "1", "user_id": "x"})


def test_a_seen_mark_must_say_when_it_was() -> None:
    with pytest.raises(ValidationError):
        FeedSeenRequest.model_validate({"up_to": "2026-12-14T09:30:00"})


def test_capped_keeps_the_first_cards_and_says_the_exact_total_and_the_cut() -> None:
    drafts = [_draft(str(index)) for index in range(5)]
    answer = capped(FeedKind.NEWS, drafts, total=7, cap=3)
    assert [card.item_key for card in answer.cards] == ["0", "1", "2"]
    assert (answer.status, answer.total, answer.truncated) == ("used", 7, True)


def test_capped_without_a_card_is_empty_never_unavailable() -> None:
    answer = capped(FeedKind.NEWS, [], total=0, cap=3)
    assert (answer.status, answer.total, answer.truncated, answer.cards) == ("empty", 0, False, ())


def test_an_unread_source_carries_no_total() -> None:
    answer = SourceResult.unavailable(FeedKind.EVENT)
    assert (answer.status, answer.total, answer.cards) == ("unavailable", None, ())
