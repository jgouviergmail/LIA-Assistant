"""An interest's stories (ADR-407): what a service's answer lists, what is told, what is left.

The story vocabulary itself (``interest_story``) is pinned with the radio that reads it
(``tests/unit/domains/radio/test_interests.py``); this file pins what the interests add:
the parsers of each service's answer, the memory of what was told, and the filter that
leaves only what is worth telling.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest

from src.domains.interests.stories import (
    STORY_KEY_CHARS,
    InterestStory,
    brave_day_range,
    brave_news_stories,
    interest_story,
    perplexity_stories,
    story_item_key,
    story_keys,
    untold_stories,
)

pytestmark = pytest.mark.unit

NOW = datetime(2026, 9, 28, 9, 0, tzinfo=UTC)
WEEK = timedelta(days=7)


def _story(
    slug: str, *, title: str | None = None, age: timedelta = timedelta(hours=3)
) -> InterestStory:
    story = interest_story(
        url=f"https://example.org/{slug}",
        title=title or f"Headline about {slug}",
        summary=f"What the article about {slug} reports.",
        outlet="Example Daily",
        published_at=NOW - age,
        found_at=NOW,
    )
    assert story is not None
    return story


class TestBraveNews:
    def _entry(self, **over: Any) -> dict[str, Any]:
        return {
            "url": "https://example.org/a?utm_source=feed",
            "title": "A <b>result</b>",
            "description": "It reports something.",
            "page_age": "2026-09-28T06:30:00",
            "profile": {"name": "Example Daily"},
            **over,
        }

    def test_an_entry_is_a_story_with_its_outlet_and_its_date_in_utc(self) -> None:
        [story] = brave_news_stories({"results": [self._entry()]}, found_at=NOW)
        assert story.url == "https://example.org/a"  # the tracking parameter is gone
        assert story.title == "A result"
        assert story.outlet == "Example Daily"
        # A date that names no zone is UTC.
        assert story.published_at == datetime(2026, 9, 28, 6, 30, tzinfo=UTC)

    def test_a_date_with_an_offset_is_the_same_instant(self) -> None:
        entry = self._entry(page_age="2026-09-28T06:30:00+02:00")
        [story] = brave_news_stories({"results": [entry]}, found_at=NOW)
        assert story.published_at == datetime(2026, 9, 28, 4, 30, tzinfo=UTC)

    @pytest.mark.parametrize("page_age", ["yesterday", None, 3])
    def test_an_unreadable_date_is_when_it_was_found(self, page_age: object) -> None:
        [story] = brave_news_stories({"results": [self._entry(page_age=page_age)]}, found_at=NOW)
        assert story.published_at == NOW

    def test_the_site_stands_in_for_a_missing_profile(self) -> None:
        entry = self._entry(profile=None, meta_url={"hostname": "news.example.org"})
        [story] = brave_news_stories({"results": [entry]}, found_at=NOW)
        assert story.outlet == "news.example.org"

    def test_what_is_no_article_is_left_out(self) -> None:
        results = ["not an entry", self._entry(url="ftp://example.org/a"), self._entry(title="")]
        assert brave_news_stories({"results": results}, found_at=NOW) == []
        assert brave_news_stories({}, found_at=NOW) == []


class TestPerplexity:
    def test_the_articles_an_answer_rests_on_are_stories(self) -> None:
        result = {
            "answer": "A synthesis.",
            "search_results": [
                {
                    "url": "https://example.org/a",
                    "title": "First",
                    "snippet": "What it says.",
                    "date": "2026-09-27",
                },
                {"url": "https://example.org/b", "title": "Second", "date": None},
                "noise",
            ],
        }
        first, second = perplexity_stories(result, found_at=NOW)
        assert (first.title, first.summary) == ("First", "What it says.")
        assert first.published_at == datetime(2026, 9, 27, tzinfo=UTC)  # a day is its midnight
        assert first.outlet == "example.org"  # the service names none: the site
        assert second.published_at == NOW

    def test_an_answer_that_lists_nothing_gives_no_story(self) -> None:
        assert perplexity_stories({"answer": "Words only."}, found_at=NOW) == []


def test_a_brave_search_covers_whole_utc_days() -> None:
    late = datetime(2026, 9, 28, 23, 30, tzinfo=UTC)
    assert brave_day_range(late, WEEK) == "2026-09-21to2026-09-28"
    # An instant given in another zone is read in UTC: 01:30 at +03:00 is still the 27th.
    east = datetime(2026, 9, 28, 1, 30, tzinfo=timezone(timedelta(hours=3)))
    assert brave_day_range(east, timedelta(days=1)) == "2026-09-26to2026-09-27"


class TestWhatIsToldAndWhatIsLeft:
    def test_an_address_has_one_key_whoever_computes_it(self) -> None:
        """The story's own key, and the one a stored message's link is remembered by."""
        story = _story("a")
        assert story_item_key(story.url) == story.item_key
        assert len(story.item_key) == STORY_KEY_CHARS

    def test_a_story_is_remembered_by_its_address_and_by_its_headline(self) -> None:
        story = _story("a")
        keys = story_keys([story])
        assert story.item_key in keys and len(keys) == 2
        assert all(len(key) == STORY_KEY_CHARS for key in keys)
        # The headline itself is never kept: only its digest.
        assert story.fingerprint not in keys

    def test_the_same_article_is_not_told_twice(self) -> None:
        told = story_keys([_story("a")])
        left = untold_stories([_story("a"), _story("b")], told, now=NOW, max_age=WEEK, limit=5)
        assert [story.url for story in left] == ["https://example.org/b"]

    def test_the_same_story_under_another_outlet_is_not_told_twice(self) -> None:
        """Another address, the same headline but for its case and punctuation."""
        told = story_keys([_story("a", title="The comet returns, at last")])
        twin = _story("elsewhere", title="THE COMET RETURNS — AT LAST!")
        assert untold_stories([twin], told, now=NOW, max_age=WEEK, limit=5) == []

    def test_one_search_never_keeps_the_same_story_twice(self) -> None:
        first = _story("a", title="The comet returns", age=timedelta(hours=1))
        twin = _story("b", title="The comet returns!", age=timedelta(hours=2))
        assert untold_stories([twin, first], (), now=NOW, max_age=WEEK, limit=5) == [first]

    def test_what_is_left_is_recent_newest_first_and_bounded(self) -> None:
        old = _story("old", age=timedelta(days=9))
        stories = [_story(f"s{hours}", age=timedelta(hours=hours)) for hours in (30, 2, 12)]
        left = untold_stories([old, *stories], (), now=NOW, max_age=WEEK, limit=2)
        assert [story.url for story in left] == [
            "https://example.org/s2",
            "https://example.org/s12",
        ]
