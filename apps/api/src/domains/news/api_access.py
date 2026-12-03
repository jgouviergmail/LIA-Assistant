"""Detached authentication and per-account rate limits for passive reads and active requests."""

from typing import Annotated

from fastapi import Depends

from src.core.constants import (
    RATE_LIMIT_NEWS_DISCOVERY_PER_MINUTE,
    RATE_LIMIT_NEWS_READS_PER_MINUTE,
    RATE_LIMIT_NEWS_WRITES_PER_MINUTE,
)
from src.core.i18n import normalize_language
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.feature_switches.guard import capability_dependencies, require_capability_fresh
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.news.translation.schemas import NewsReadContext
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context
from src.infrastructure.rate_limiting.user_limiter import create_user_rate_limiter

NewsUser = Annotated[User, Depends(get_current_active_session_for_stream)]
read_rate = create_user_rate_limiter(
    "news_read",
    RATE_LIMIT_NEWS_READS_PER_MINUTE,
    authenticate=get_current_active_session_for_stream,
)
write_rate = create_user_rate_limiter(
    "news_write",
    RATE_LIMIT_NEWS_WRITES_PER_MINUTE,
    authenticate=get_current_active_session_for_stream,
)
discovery_rate = create_user_rate_limiter(
    "news_discovery",
    RATE_LIMIT_NEWS_DISCOVERY_PER_MINUTE,
    authenticate=get_current_active_session_for_stream,
)


async def fresh_news_authority() -> None:
    """A cached allow cannot override a current operator refusal; no session survives the dependency."""
    async with get_db_context() as db:
        await require_capability_fresh(db, PlatformCapability.NEWS)


NEWS_ABILITY = [*capability_dependencies(PlatformCapability.NEWS), Depends(fresh_news_authority)]


async def fresh_news_ai_authority() -> None:
    """Optional assistance has its own current operator boundary."""
    async with get_db_context() as db:
        await require_capability_fresh(db, PlatformCapability.NEWS_AI)


NEWS_AI_ABILITY = [
    *capability_dependencies(PlatformCapability.NEWS_AI),
    Depends(fresh_news_ai_authority),
]


def reader_context(user: User) -> NewsReadContext:
    """Backend target language always passes through the canonical declared-language seam."""
    return NewsReadContext(user.id, normalize_language(user.language))
