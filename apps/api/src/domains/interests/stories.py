"""An interest's stories: the dated articles a search found about it (ADR-407).

What LIA tells a person about an interest starts from ARTICLES — an address, a
headline, what it reports, who published it and when — never from a page of search
results. The vocabulary is the radio's (ADR-324 decision 40, which reads it from
here): a story found for a notification and a story filed for a news programme are
the same thing.

Pure, no I/O:

- :func:`interest_story` — one search result as a story, or nothing when it is no
  article (a commercial page, an address no store keeps, an empty headline);
- :func:`brave_news_stories`, :func:`perplexity_stories` — what each service's
  answer lists, as stories; :func:`brave_day_range` — the days a Brave search covers;
  :func:`iso_instant` — a service's ISO date as an instant;
- :func:`story_item_key`, :func:`story_keys` and :func:`untold_stories` — what remembers a story as told
  (its address and its headline's fingerprint, so the same story under another
  outlet is not told twice) and what is left to tell.
"""

from __future__ import annotations

import hashlib
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Final
from urllib.parse import urlsplit

from src.domains.shared.commercial_content import editorial_excerpt, is_commercial_content
from src.domains.shared.web_articles import (
    OUTLET_MAX_CHARS,
    SUMMARY_MAX_CHARS,
    TITLE_MAX_CHARS,
    canonical_url,
    fingerprint,
    plain_text,
)

#: Length of a story key: a truncated SHA-256, the size the ledger's column holds.
STORY_KEY_CHARS: Final[int] = 40


@dataclass(frozen=True, slots=True)
class InterestStory:
    """One article a search found about an interest.

    Attributes:
        item_key: Its identity: a digest of its canonical address.
        url: The article (canonical).
        title: The headline.
        summary: What the search said it reports (may be empty).
        outlet: The outlet that published it.
        published_at: When it was published — when it was found, when unknown.
        fingerprint: The same story across outlets.
    """

    item_key: str
    url: str
    title: str
    summary: str
    outlet: str
    published_at: datetime
    fingerprint: str


def story_item_key(canonical: str) -> str:
    """An article's identity: a digest of its canonical address.

    The one computation of it — a story found by a search, and a link an older message
    kept, are the same article when their keys are equal.

    Args:
        canonical: The article's canonical address (:func:`canonical_url`).

    Returns:
        The key, :data:`STORY_KEY_CHARS` characters long.
    """
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:STORY_KEY_CHARS]


def interest_story(
    *,
    url: str,
    title: str,
    summary: str,
    outlet: str,
    published_at: datetime | None,
    found_at: datetime,
) -> InterestStory | None:
    """One search result as a story, or ``None`` when it is no web article.

    Args:
        url: The result's address.
        title: Its headline (may hold markup).
        summary: What the search says it reports (may hold markup).
        outlet: The outlet the search names (may be empty).
        published_at: Its date, when the search gives one (aware).
        found_at: When it was found (aware), the ceiling of every date.

    Returns:
        The story, or ``None`` for a commercial page, an address no store keeps or
        an empty headline.
    """
    if is_commercial_content(title, summary=summary):
        return None
    canonical = canonical_url(url, url)
    headline = plain_text(title, TITLE_MAX_CHARS)
    if canonical is None or not headline:
        return None
    text = plain_text(editorial_excerpt(summary), SUMMARY_MAX_CHARS)
    site = (urlsplit(canonical).hostname or "").removeprefix("www.")
    return InterestStory(
        item_key=story_item_key(canonical),
        url=canonical,
        title=headline,
        summary=text if text != headline else "",
        outlet=plain_text(outlet, OUTLET_MAX_CHARS) or site[:OUTLET_MAX_CHARS],
        published_at=min(published_at, found_at) if published_at is not None else found_at,
        fingerprint=fingerprint(headline),
    )


def brave_day_range(found_at: datetime, max_age: timedelta) -> str:
    """The UTC days a Brave search covers, in its custom range (``YYYY-MM-DDtoYYYY-MM-DD``).

    Args:
        found_at: The instant of the search (aware).
        max_age: The oldest article worth finding.

    Returns:
        The ``freshness`` value: from ``max_age`` ago to today, whole days.
    """
    until = found_at.astimezone(UTC)
    since = until - max_age
    return f"{since:%Y-%m-%d}to{until:%Y-%m-%d}"


def _text(entry: dict[str, Any], key: str) -> str:
    value = entry.get(key)
    return value if isinstance(value, str) else ""


def iso_instant(value: object) -> datetime | None:
    """A service's ISO date as an instant, read as UTC when it names no zone.

    Args:
        value: What the service gave (Brave's ``page_age``, a news engine's date).

    Returns:
        The instant, or None when there is none or nobody can read it.
    """
    if not isinstance(value, str):
        return None
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError:
        return None
    return stamp.replace(tzinfo=UTC) if stamp.tzinfo is None else stamp.astimezone(UTC)


def _day(value: object) -> datetime | None:
    """A ``YYYY-MM-DD`` date as its midnight in UTC."""
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value[:10]).replace(tzinfo=UTC)
    except ValueError:
        return None


def _brave_outlet(entry: dict[str, Any]) -> str:
    """The outlet a Brave news entry names: its profile, else its site."""
    profile = entry.get("profile")
    if isinstance(profile, dict):
        return _text(profile, "name")
    site = entry.get("meta_url")
    return _text(site, "hostname") if isinstance(site, dict) else ""


def brave_news_stories(data: dict[str, Any], *, found_at: datetime) -> list[InterestStory]:
    """The articles a Brave NEWS answer lists, as stories.

    Args:
        data: The answer of the ``news`` endpoint.
        found_at: When it was asked (aware).

    Returns:
        The stories, in the service's order; an entry that is no article is left out.
    """
    stories: list[InterestStory] = []
    for entry in data.get("results") or []:
        if not isinstance(entry, dict):
            continue
        story = interest_story(
            url=_text(entry, "url"),
            title=_text(entry, "title"),
            summary=_text(entry, "description"),
            outlet=_brave_outlet(entry),
            published_at=iso_instant(entry.get("page_age")),
            found_at=found_at,
        )
        if story is not None:
            stories.append(story)
    return stories


def perplexity_stories(result: dict[str, Any], *, found_at: datetime) -> list[InterestStory]:
    """The articles a Perplexity answer rests on (``search_results``), as stories.

    Args:
        result: The client's answer.
        found_at: When it was asked (aware).

    Returns:
        The stories, in the service's order; an entry that is no article is left out.
    """
    stories: list[InterestStory] = []
    for entry in result.get("search_results") or []:
        if not isinstance(entry, dict):
            continue
        story = interest_story(
            url=_text(entry, "url"),
            title=_text(entry, "title"),
            summary=_text(entry, "snippet"),
            outlet="",
            published_at=_day(entry.get("date")),
            found_at=found_at,
        )
        if story is not None:
            stories.append(story)
    return stories


def story_keys(stories: Iterable[InterestStory]) -> list[str]:
    """What remembers these stories as told: each one's address and headline, digested.

    Two keys a story: its address (the same article) and the fingerprint of its
    headline (the same story under another outlet). A headline is the person's
    interest in words: only its digest is kept.

    Args:
        stories: The stories told.

    Returns:
        The keys, without duplicates, in the stories' order.
    """
    keys: dict[str, None] = {}
    for story in stories:
        keys[story.item_key] = None
        if story.fingerprint:
            digest = hashlib.sha256(story.fingerprint.encode("utf-8")).hexdigest()
            keys[digest[:STORY_KEY_CHARS]] = None
    return list(keys)


def stories_as_facts(stories: Sequence[InterestStory]) -> str:
    """Stories as a block of facts another writer reads (the heartbeat's message).

    A shape, no words: a numbered headline with its outlet and its day, then what it
    reports. The reader's own prompt says what the block is.

    Args:
        stories: The stories, in the order they are numbered.

    Returns:
        One paragraph a story; empty when there is none.
    """
    blocks: list[str] = []
    for number, story in enumerate(stories, 1):
        head = f"{number}. {story.title} ({story.outlet}, {story.published_at:%Y-%m-%d})"
        blocks.append(f"{head}\n   {story.summary}" if story.summary else head)
    return "\n\n".join(blocks)


def untold_stories(
    stories: Sequence[InterestStory],
    told_keys: Collection[str],
    *,
    now: datetime,
    max_age: timedelta,
    limit: int,
) -> list[InterestStory]:
    """What is left to tell: recent stories the person was not told, newest first.

    Args:
        stories: What a search found.
        told_keys: The keys of every story the person was already told.
        now: The instant (aware).
        max_age: The oldest story worth telling.
        limit: The most stories kept.

    Returns:
        At most ``limit`` stories, newest first, each once (the same story found
        under two outlets is kept under the first).
    """
    oldest = now - max_age
    seen = set(told_keys)
    kept: list[InterestStory] = []
    for story in sorted(stories, key=lambda found: found.published_at, reverse=True):
        keys = story_keys([story])
        if story.published_at < oldest or not seen.isdisjoint(keys):
            continue
        seen.update(keys)
        kept.append(story)
    return kept[:limit]


__all__ = [
    "STORY_KEY_CHARS",
    "InterestStory",
    "brave_day_range",
    "brave_news_stories",
    "interest_story",
    "iso_instant",
    "perplexity_stories",
    "stories_as_facts",
    "story_item_key",
    "story_keys",
    "untold_stories",
]
