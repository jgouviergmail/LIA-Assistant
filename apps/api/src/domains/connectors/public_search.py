"""The public web search an act of a section reads, through ONE door (News, Media).

An explanation of a News article, its fact-check and « Why watch it » in Media each search the
public web before a model writes (owner, 2026-12-01 and 2026-12-05). Which search serves a
person is decided here once: the web-search capability must be on, then the person's own Brave
key when they connected one, else the instance's search (ADR-382), else none. The search itself
goes through the native clients, which own their transport policy.

Reads metadata in a session of its own and holds none across the network (ADR-304). What a
search consulted is filed by its CALLER, under the caller's surface and run: this door reads,
it records nothing (``effects/direct_client_callers`` exempts ``domains/connectors/``).
"""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from src.core.constants import BRAVE_SEARCH_MAX_QUERY_CHARS, BRAVE_SEARCH_MAX_QUERY_WORDS
from src.core.exceptions import AuthorizationError
from src.domains.connectors.clients.brave_search_client import BraveSearchClient
from src.domains.connectors.instance_search import WebLink, search_instance
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.service import ConnectorService
from src.domains.feature_switches.guard import require_capability_fresh
from src.domains.feature_switches.registry import PlatformCapability
from src.infrastructure.database.session import get_db_context

#: The services a public search may run on, as the consultation register names them.
PublicSearchProvider = Literal["brave", "searxng"]


class _BraveItem(BaseModel):
    """Only the link data consumed from the native client."""

    title: str = Field(description="Provider title")
    url: str = Field(description="Provider address")
    description: str = Field(default="", description="Provider snippet")


class _BraveWeb(BaseModel):
    """Native web-result envelope."""

    results: list[_BraveItem] = Field(default_factory=list, description="Provider links")


class _BraveAnswer(BaseModel):
    """Native result with an optional web section."""

    web: _BraveWeb | None = Field(default=None, description="Absent when no links were found")


def bounded_query(head: str, tail: str = "") -> str | None:
    """Words to search, within the bounds every search service takes.

    Args:
        head: What the search is about (a title, a name): it gives way first.
        tail: What turns the search towards an angle: kept whole.

    Returns:
        The words to search, or None when the head holds none.
    """
    words = tail.split()
    kept = head.split()[: max(BRAVE_SEARCH_MAX_QUERY_WORDS - len(words), 0)]
    suffix = (" " + " ".join(words)) if words else ""
    start = " ".join(kept)[: max(BRAVE_SEARCH_MAX_QUERY_CHARS - len(suffix), 0)].strip()
    return start + suffix if start else None


async def offered_public_search(owner: UUID) -> tuple[PublicSearchProvider | None, str | None]:
    """Which search serves this person, and their key: metadata only, in a session of its own.

    Args:
        owner: Whose act it is.

    Returns:
        The service and the person's own key for the one that takes it; none when the
        capability is off or no search is offered.
    """
    async with get_db_context() as db:
        try:
            await require_capability_fresh(db, PlatformCapability.WEB_SEARCH)
        except AuthorizationError:
            return None, None
        service = ConnectorService(db)
        if await service.is_connector_active(owner, ConnectorType.BRAVE_SEARCH):
            credentials = await service.get_api_key_credentials(owner, ConnectorType.BRAVE_SEARCH)
            if credentials is not None:
                return "brave", credentials.api_key
        if await service.is_connector_active(owner, ConnectorType.SEARXNG):
            return "searxng", None
    return None, None


async def search_public_web(
    owner: UUID,
    language: str,
    query: str,
    provider: PublicSearchProvider,
    key: str | None,
    *,
    count: int,
) -> list[WebLink]:
    """One search through the native clients, best result first.

    Args:
        owner: Whose act it is.
        language: The reader's language.
        query: The words to search, already within the services' bounds.
        provider: The search that serves this person.
        key: Their own key, for the service that takes one.
        count: How many results to ask for.

    Returns:
        The links, best first.

    Raises:
        ValueError: Brave was named without a key.
        Exception: Whatever the native client raises: the caller says it as a failed search.
    """
    if provider == "searxng":
        return await search_instance(query, user_id=owner, language=language, count=count)
    if key is None:
        raise ValueError("public_search_credentials_unavailable")
    client = BraveSearchClient(api_key=key, user_id=owner, language=language)
    try:
        answer = _BraveAnswer.model_validate(await client.search_or_raise(query, count=count))
        results = answer.web.results if answer.web else []
        return [WebLink(item.title, item.url, item.description, "") for item in results]
    finally:
        await client.close()


__all__ = [
    "PublicSearchProvider",
    "bounded_query",
    "offered_public_search",
    "search_public_web",
]
