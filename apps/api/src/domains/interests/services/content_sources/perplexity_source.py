"""The person's own Perplexity key as a source of an interest's stories (ADR-407).

A Perplexity answer rests on articles it lists (``search_results``: an address, a
headline, an excerpt, a day): those are the stories. Their key, their spend: never
recorded as the platform's (the owner's rule), and every search one consultation of
the surface, filed by the finder.

References:
    - Client: src/domains/connectors/clients/perplexity_client.py
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from src.core.config import settings
from src.domains.connectors.clients.perplexity_client import PerplexityClient
from src.domains.connectors.models import ConnectorType
from src.domains.interests.services.content_sources.base import ConnectorKeys, recency_covering
from src.domains.interests.stories import InterestStory, perplexity_stories


class PerplexityContentSource:
    """Searches the recent articles about an interest with the person's own Perplexity key."""

    source_name: str = "perplexity"

    def __init__(self, keys: ConnectorKeys | None = None) -> None:
        """Initialize the source with no client yet.

        Args:
            keys: The person's keys, shared by the sources of a search.
        """
        self._keys = keys if keys is not None else ConnectorKeys()
        self._clients: dict[str, PerplexityClient] = {}

    def _client(self, api_key: str, user_id: str) -> PerplexityClient:
        """The person's client, created once per sweep."""
        if user_id not in self._clients:
            self._clients[user_id] = PerplexityClient(api_key=api_key, user_id=UUID(user_id))
        return self._clients[user_id]

    async def applies(self, user_id: str | None) -> bool:
        """Whether Perplexity would be asked: only with the person's own key.

        Args:
            user_id: Whose interest.

        Returns:
            True when the person configured a Perplexity key.

        Raises:
            ConnectorKeyUnreadable: Their key could not be read.
        """
        if not user_id:
            return False
        return bool(await self._keys.get(user_id, ConnectorType.PERPLEXITY))

    async def search(
        self, topic: str, *, user_id: str, language: str, found_at: datetime
    ) -> list[InterestStory]:
        """The articles a Perplexity search about ``topic`` rests on.

        Args:
            topic: What to search.
            user_id: Whose interest (their key).
            language: The person's language (the search reads the topic as written).
            found_at: The instant of the search (aware).

        Returns:
            The stories found, possibly none.

        Raises:
            LookupError: The person has no key (a search asked without :meth:`applies`).
            ConnectorKeyUnreadable: Their key could not be read.
            Exception: Perplexity could not answer (its client raises).
        """
        api_key = await self._keys.get(user_id, ConnectorType.PERPLEXITY)
        if not api_key:
            raise LookupError("no Perplexity key for this account")
        result = await self._client(api_key, user_id).search(
            topic,
            search_recency_filter=recency_covering(settings.interest_story_max_age_days),
            return_citations=True,
        )
        return perplexity_stories(result, found_at=found_at)

    async def close(self) -> None:
        """Close every client opened for the sweep."""
        for client in self._clients.values():
            await client.close()
        self._clients.clear()
