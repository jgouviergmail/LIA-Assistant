"""Drop passive News snapshots before their addressed refresh hint leaves."""

from uuid import UUID

from src.core.i18n import SUPPORTED_LANGUAGES
from src.domains.briefing.constants import SECTION_NEWS
from src.domains.briefing.section_outcomes import bump_section_generation, section_keys
from src.infrastructure.cache.redis import get_redis_cache


async def invalidate_news_card(owner: UUID) -> None:
    """Fence in-flight writes, then remove every language and historical side key.

    Args:
        owner: The account whose committed News selection changed.

    Raises:
        Exception: Cache failures propagate to the after-commit publisher, which
            logs their facts and still announces a live database reread.
    """
    await bump_section_generation(user_id=owner, section=SECTION_NEWS)
    keys: list[str] = []
    for language in SUPPORTED_LANGUAGES:
        scoped = section_keys(
            user_id=owner, language=language, section=SECTION_NEWS, cache_section=SECTION_NEWS
        )
        keys.extend((scoped.cache, scoped.last_good, scoped.marker))
    redis = await get_redis_cache()
    await redis.delete(*keys)
