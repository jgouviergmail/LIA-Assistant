"""The News card reads retained local records; visiting home never prepares an article."""

from uuid import UUID

from src.core.config import settings
from src.core.time_utils import now_utc
from src.domains.briefing.constants import ERROR_CODE_NEWS_SOURCES_NOT_CONFIGURED
from src.domains.briefing.exceptions import ConnectorNotConfiguredError
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.news.overview import NewsOverview, read_news_overview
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
