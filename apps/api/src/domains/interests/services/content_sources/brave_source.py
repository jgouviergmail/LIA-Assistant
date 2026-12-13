"""The person's own Brave key as a source of an interest's stories (ADR-407).

Brave's NEWS endpoint lists articles with their outlet and their date, over the days
the stories are worth telling. Their key, their spend: never recorded as the
platform's (the owner's rule), and every search one consultation of the surface,
filed by the finder.

References:
    - Client: src/domains/connectors/clients/brave_search_client.py
"""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID

from src.core.config import settings
from src.domains.connectors.clients.brave_search_client import BraveSearchClient
from src.domains.connectors.models import ConnectorType
from src.domains.interests.services.content_sources.base import ConnectorKeys
from src.domains.interests.stories import InterestStory, brave_day_range, brave_news_stories


class BraveSearchContentSource:
    """Searches the news about an interest with the person's own Brave key."""

    source_name: str = "brave"

    def __init__(self, keys: ConnectorKeys | None = None) -> None:
        """Initialize the source with no client yet.

        Args:
            keys: The person's keys, shared by the sources of a search.
        """
        self._keys = keys if keys is not None else ConnectorKeys()
        self._clients: dict[str, BraveSearchClient] = {}

    def _client(self, api_key: str, user_id: str, language: str) -> BraveSearchClient:
        """The person's client for a language, created once per sweep."""
        cache_key = f"{user_id}:{language}"
        if cache_key not in self._clients:
            self._clients[cache_key] = BraveSearchClient(
                api_key=api_key, language=language, user_id=UUID(user_id)
            )
        return self._clients[cache_key]

    async def applies(self, user_id: str | None) -> bool:
        """Whether Brave would be asked: only with the person's own key.

        Args:
            user_id: Whose interest.

        Returns:
            True when the person configured a Brave Search key.

        Raises:
            ConnectorKeyUnreadable: Their key could not be read.
        """
        if not user_id:
            return False
        return bool(await self._keys.get(user_id, ConnectorType.BRAVE_SEARCH))

    async def search(
        self, topic: str, *, user_id: str, language: str, found_at: datetime
    ) -> list[InterestStory]:
        """The news about ``topic`` over the days a story is worth telling.

        Args:
            topic: What to search.
            user_id: Whose interest (their key).
            language: The person's language — the canonical code, which the client
                maps to Brave's own vocabulary.
            found_at: The instant of the search (aware).

        Returns:
            The stories found, possibly none.

        Raises:
            LookupError: The person has no key (a search asked without :meth:`applies`).
            ConnectorKeyUnreadable: Their key could not be read.
            ConnectorAPIError, httpx.HTTPError: Brave could not answer.
        """
        api_key = await self._keys.get(user_id, ConnectorType.BRAVE_SEARCH)
        if not api_key:
            raise LookupError("no Brave Search key for this account")
        data = await self._client(api_key, user_id, language).search_or_raise(
            query=topic,
            endpoint="news",
            count=settings.interest_story_search_count,
            freshness=brave_day_range(
                found_at, timedelta(days=settings.interest_story_max_age_days)
            ),
        )
        return brave_news_stories(data, found_at=found_at)

    async def close(self) -> None:
        """Close every client opened for the sweep."""
        for client in self._clients.values():
            await client.close()
        self._clients.clear()
