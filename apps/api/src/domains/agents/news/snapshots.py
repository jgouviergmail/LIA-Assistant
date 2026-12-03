"""Checkpointed News references are data, never durable authority to reread removed sources."""

from collections.abc import Mapping, Sequence
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from src.core.constants import NEWS_TOOL_PAGE_SIZE_MAX
from src.core.exceptions import BaseAPIException
from src.domains.agents.news.authority import require_references
from src.domains.agents.news.projection import NewsArticleItem
from src.domains.agents.news.references import decode_ref
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.news.snapshot import news_snapshot
from src.domains.news.translation.schemas import NewsReadContext


async def news_context_read_allowed(owner: str, items: Sequence[Mapping[str, object]]) -> bool:
    """Revalidate the whole bounded context; one withdrawn identity invalidates the snapshot."""
    if not items or len(items) > NEWS_TOOL_PAGE_SIZE_MAX:
        return False
    try:
        if not await is_capability_enabled(PlatformCapability.NEWS):
            return False
        selected = tuple(
            NewsArticleItem.model_validate(
                {key: value for key, value in item.items() if key != "index"}
            )
            for item in items
        )
        identity = UUID(owner)
        language = selected[0].language
        if any(item.owner_id != identity or item.language != language for item in selected):
            return False
        async with news_snapshot() as db:
            await require_references(
                db,
                NewsReadContext(identity, language),
                tuple(decode_ref(item.id) for item in selected),
            )
        return True
    except BaseAPIException, ValidationError, ValueError, SQLAlchemyError, OSError, TimeoutError:
        return False
