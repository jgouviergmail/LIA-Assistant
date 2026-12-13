"""The Composio catalogue as the person sees it: cached per account, read exactly.

The vendor's toolkit list (every page, bounded) is read on the person's key and cached
for the account (family ``composio:catalogue``, a cache a reset never needs to drop).
A page and its counts come from ONE filtered reading of the whole list (ADR-185): the
total is exact and the categories are counted over everything. Each toolkit says how it
connects and where the person stands with it — read from their own servers, never from
the vendor. A logo is kept only from the vendor's logo host.
"""

from __future__ import annotations

import json
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import ValidationError

from src.core.config import settings
from src.core.constants import (
    COMPOSIO_CATALOGUE_PAGE_SIZE_DEFAULT,
    COMPOSIO_LOGO_HOST,
    REDIS_KEY_COMPOSIO_CATALOGUE_PREFIX,
)
from src.domains.connectors.clients.composio_models import ComposioToolkit
from src.domains.user_mcp.composio.identity import client_for
from src.domains.user_mcp.composio.schemas import (
    ComposioCataloguePage,
    ComposioCategoryCount,
    ComposioToolkitItem,
    ToolkitState,
)
from src.domains.user_mcp.models import UserMCPServerStatus
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)


class ServerRow(Protocol):
    """What the catalogue reads of one of the person's Composio servers."""

    @property
    def id(self) -> UUID: ...

    @property
    def managed_item(self) -> str | None: ...

    @property
    def status(self) -> str: ...

    @property
    def is_enabled(self) -> bool: ...


@dataclass(frozen=True, slots=True)
class CatalogueQuery:
    """What the person asks of the catalogue.

    Attributes:
        query: Words every toolkit kept must contain (name, slug or description).
        category: Keep this category only.
        state: Keep the toolkits where the person stands so.
        offset: Where the page starts.
        limit: The page's size.
    """

    query: str = ""
    category: str | None = None
    state: ToolkitState | None = None
    offset: int = 0
    limit: int = COMPOSIO_CATALOGUE_PAGE_SIZE_DEFAULT


def _fold(text: str) -> str:
    """Text as a search compares it: accents and case set aside."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def _state(row: ServerRow | None) -> ToolkitState:
    if row is None:
        return "available"
    if not row.is_enabled:
        return "disabled"
    if row.status == UserMCPServerStatus.ACTIVE.value:
        return "connected"
    if row.status == UserMCPServerStatus.AUTH_REQUIRED.value:
        return "pending"
    return "error"


def _logo(url: str | None) -> str | None:
    return url if url and urlsplit(url).hostname == COMPOSIO_LOGO_HOST else None


def _item(toolkit: ComposioToolkit, row: ServerRow | None) -> ComposioToolkitItem:
    return ComposioToolkitItem(
        slug=toolkit.slug,
        name=toolkit.name,
        description=toolkit.description,
        logo=_logo(toolkit.logo),
        tools_count=toolkit.tools_count,
        categories=list(toolkit.categories),
        connection=toolkit.connection,
        state=_state(row),
        server_id=row.id if row is not None else None,
    )


def _kept(item: ComposioToolkitItem, query: CatalogueQuery, words: list[str]) -> bool:
    if query.category and query.category.casefold() not in (c.casefold() for c in item.categories):
        return False
    if query.state and item.state != query.state:
        return False
    haystack = _fold(f"{item.name} {item.slug} {item.description}")
    return all(word in haystack for word in words)


def catalogue_page(
    toolkits: Sequence[ComposioToolkit], rows: Sequence[ServerRow], query: CatalogueQuery
) -> ComposioCataloguePage:
    """One page of the catalogue for the person, its exact total and counted categories.

    Args:
        toolkits: The whole catalogue, in the vendor's order.
        rows: The person's Composio servers.
        query: What the person asks.

    Returns:
        The page.
    """
    by_item = {row.managed_item: row for row in rows if row.managed_item}
    items = [_item(toolkit, by_item.get(toolkit.slug)) for toolkit in toolkits]
    words = _fold(query.query).split()
    kept = [item for item in items if _kept(item, query, words)]
    counts = Counter(category for item in items for category in item.categories)
    return ComposioCataloguePage(
        items=kept[query.offset : query.offset + query.limit],
        total=len(kept),
        offset=query.offset,
        limit=query.limit,
        categories=[
            ComposioCategoryCount(name=name, count=count) for name, count in sorted(counts.items())
        ],
    )


def _key(account_id: UUID) -> str:
    return f"{REDIS_KEY_COMPOSIO_CATALOGUE_PREFIX}{account_id}"


async def _cached(account_id: UUID) -> list[ComposioToolkit] | None:
    raw = await (await get_redis_cache()).get(_key(account_id))
    if not raw:
        return None
    try:
        return [ComposioToolkit.model_validate(item) for item in json.loads(raw)]
    except ValueError, TypeError, ValidationError:
        # An unreadable entry is read again from the vendor, never served.
        logger.info("composio_catalogue_cache_unreadable")
        return None


async def read_toolkits(account_id: UUID) -> list[ComposioToolkit]:
    """The whole catalogue, from the account's cache or every page of the vendor's list.

    Args:
        account_id: The account (whose key reads it, whose cache keeps it).

    Returns:
        The toolkits, in the vendor's order.

    Raises:
        PlatformUnavailableError: Composio is off, or the connector is not active.
        ComposioError: The vendor failed (or its cursor never ended).
    """
    cached = await _cached(account_id)
    if cached is not None:
        return cached
    client = await client_for(account_id)
    try:
        toolkits = list(await client.list_toolkits())
    finally:
        await client.close()
    await (await get_redis_cache()).set(
        _key(account_id),
        json.dumps([toolkit.model_dump(mode="json") for toolkit in toolkits]),
        ex=settings.composio_catalogue_cache_ttl_seconds,
    )
    return toolkits


__all__ = ["CatalogueQuery", "ServerRow", "catalogue_page", "read_toolkits"]
