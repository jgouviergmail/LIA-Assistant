"""Every kind of the feed has its source, and the boot refuses one that does not (ADR-422)."""

from __future__ import annotations

import pytest

from src.domains.feed.constants import FeedKind
from src.domains.feed.sources.base import FeedSource
from src.domains.feed.sources.registry import FEED_SOURCES, assert_feed_registry_completeness
from src.infrastructure.startup import registries
from src.infrastructure.startup.errors import StartupCompletenessError

pytestmark = pytest.mark.unit


def test_the_real_registry_draws_every_kind_with_its_own_source() -> None:
    assert_feed_registry_completeness()
    assert set(FEED_SOURCES) == set(FeedKind)


def test_a_kind_without_a_source_is_refused() -> None:
    amputated: dict[FeedKind, FeedSource] = {
        kind: source for kind, source in FEED_SOURCES.items() if kind is not FeedKind.TV
    }
    with pytest.raises(RuntimeError, match="tv"):
        assert_feed_registry_completeness(amputated)


def test_a_source_filed_under_another_kind_is_refused() -> None:
    swapped = {**FEED_SOURCES, FeedKind.TV: FEED_SOURCES[FeedKind.CINEMA]}
    with pytest.raises(RuntimeError, match="tv"):
        assert_feed_registry_completeness(swapped)


def test_the_boot_stops_on_an_incomplete_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    def incomplete() -> None:
        raise RuntimeError("feed kinds without a source: ['tv']")

    monkeypatch.setattr(
        "src.domains.feed.sources.registry.assert_feed_registry_completeness", incomplete
    )
    with pytest.raises(StartupCompletenessError, match="feed_registry_incomplete"):
        registries.init_feed_sources()
