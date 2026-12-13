"""The instance's web search as a source of an interest's stories (ADR-382, ADR-407).

A person with no Brave key of their own had their interests searched by Perplexity
(their key too) or not at all. When the operator runs a SearXNG, it searches the
recent NEWS for them — and only for them: a person who configured Brave is searched
with it, their choice wins (ADR-307), so this source does not apply to them.

A news item of this engine carries its age and outlet as one line of text: the line
travels with the excerpt it dates. When an engine gives a machine date, the story is
dated by it — so the age a story is worth telling at applies — else when it was found.

A search that failed RAISES: the finder files it failed and moves on, it is never
« nothing found » (ADR-303).
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from src.core.config import settings
from src.domains.connectors.instance_search import (
    INSTANCE_SEARCH_SOURCE,
    instance_search_available,
    search_instance,
)
from src.domains.connectors.models import ConnectorType
from src.domains.interests.services.content_sources.base import ConnectorKeys, recency_covering
from src.domains.interests.stories import InterestStory, interest_story, iso_instant


class SearXNGContentSource:
    """The instance's SearXNG, searched for a person with no Brave key of their own."""

    source_name: str = INSTANCE_SEARCH_SOURCE

    def __init__(self, keys: ConnectorKeys | None = None) -> None:
        """Initialize the source.

        Args:
            keys: The person's keys, shared by the sources of a search: the Brave key
                decides whether this source applies.
        """
        self._keys = keys if keys is not None else ConnectorKeys()

    async def applies(self, user_id: str | None) -> bool:
        """Whether the instance's search would be asked for this person.

        Args:
            user_id: Whose interest.

        Returns:
            True when the person has no Brave key and the instance runs a search.

        Raises:
            ConnectorKeyUnreadable: Their Brave key could not be read: the instance
                never stands in for a key it could not read.
        """
        if not user_id:
            return False
        if await self._keys.get(user_id, ConnectorType.BRAVE_SEARCH):
            return False
        return await instance_search_available()

    async def search(
        self, topic: str, *, user_id: str, language: str, found_at: datetime
    ) -> list[InterestStory]:
        """The recent news about ``topic``.

        Args:
            topic: What to search.
            user_id: Whose interest (logging, read budget).
            language: The person's language (canonical code).
            found_at: The instant of the search (aware): the ceiling of every date,
                and the date of a story no engine dated.

        Returns:
            The stories found, possibly none.

        Raises:
            Exception: The search failed — filed failed by the finder.
        """
        links = await search_instance(
            topic,
            user_id=UUID(user_id),
            language=language,
            count=settings.interest_story_search_count,
            recency=recency_covering(settings.interest_story_max_age_days),
            news=True,
        )
        stories: list[InterestStory] = []
        for link in links:
            story = interest_story(
                url=link.url,
                title=link.title,
                summary=link.excerpt,
                outlet="",
                published_at=iso_instant(link.published),
                found_at=found_at,
            )
            if story is not None:
                stories.append(story)
        return stories

    async def close(self) -> None:
        """Nothing is held: the instance's client lives for one search."""
