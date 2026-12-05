"""The News card reads retained local records; visiting home never prepares an article."""

from uuid import UUID

from src.core.config import settings
from src.core.time_utils import now_utc
from src.domains.briefing.constants import ERROR_CODE_NEWS_SOURCES_NOT_CONFIGURED
from src.domains.briefing.exceptions import ConnectorNotConfiguredError
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.news.overview import NewsOverview, read_news_overview
from src.domains.news.queries import read_news_page
from src.domains.news.read_schemas import NewsPage, NewsQuery
from src.domains.news.snapshot import news_snapshot


class NewsSourcesNotConfiguredError(ConnectorNotConfiguredError):
    """The person can choose a first source; an operator withdrawal is not that invitation."""

    error_code = ERROR_CODE_NEWS_SOURCES_NOT_CONFIGURED


async def fetch_news(*, user_id: UUID, language: str) -> NewsOverview:
    """Read this account's prepared titles, exact unread count and source observations.

    Args:
        user_id: The authenticated reader.
        language: Their declared language.

    Returns:
        Local evidence, including honest pending/paused/partial states.

    Raises:
        ConnectorNotConfiguredError: No subscription exists; its code distinguishes
            an actionable first-source setup from an operator withdrawal.
    """
    enabled = await is_capability_enabled(PlatformCapability.NEWS)
    async with news_snapshot() as db:
        data = await read_news_overview(
            db, user_id, language=language, limit=settings.briefing_max_news_items, now=now_utc()
        )
    if data.sources.total == 0:
        if enabled:
            raise NewsSourcesNotConfiguredError("news")
        raise ConnectorNotConfiguredError("news")
    return data if enabled else data.model_copy(update={"collection": "disabled"})


async def fetch_news_matches(*, user_id: UUID, language: str, search: str, limit: int) -> NewsPage:
    """The retained articles whose translated title or preview holds the words, newest first.

    What a routine watching the News reads (ADR-322 amendment 2026-12-04), behind the
    card's own gates: a check fetches, prepares and translates nothing, and News the
    operator withdrew, or a person with no source yet, is « not configured » — never
    « nothing matches ».

    Args:
        user_id: The reader.
        language: Their declared language: the words are matched in it.
        search: The words to find; the News search's own needle.
        limit: How many articles are read at most.

    Returns:
        The feed's own page for that search.

    Raises:
        ConnectorNotConfiguredError: News are switched off, or no subscription exists.
    """
    overview = await fetch_news(user_id=user_id, language=language)
    if overview.collection == "disabled":
        raise ConnectorNotConfiguredError("news")
    async with news_snapshot() as db:
        return await read_news_page(
            db, user_id, NewsQuery(search=search, limit=limit), language=language
        )
