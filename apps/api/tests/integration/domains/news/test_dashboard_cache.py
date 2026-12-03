"""Real Redis: all locales withdraw together and an older read cannot republish."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.i18n import SUPPORTED_LANGUAGES
from src.domains.briefing.news_invalidation import invalidate_news_card
from src.domains.briefing.schemas import CardSection, CardStatus
from src.domains.briefing.section_outcomes import (
    persist_live_outcome,
    read_generation,
    section_keys,
)
from src.domains.news import events
from src.infrastructure.async_utils import wait_all_background_tasks
from src.infrastructure.cache.redis import get_redis_cache

pytestmark = pytest.mark.integration


async def test_commit_withdraws_cache_before_the_hint_leaves(
    async_engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = uuid4()
    redis = await get_redis_cache()
    scoped = section_keys(user_id=owner, language="fr", section="news", cache_section="news")
    seen: list[UUID] = []

    async def publish(account: UUID, payload: dict[str, object]) -> bool:
        assert await redis.get(scoped.cache) is None
        assert payload["user_id"] == str(owner)
        seen.append(account)
        return True

    monkeypatch.setattr(events, "_invalidator", invalidate_news_card)
    monkeypatch.setattr(events, "publish_to_user", publish)
    try:
        await redis.set(scoped.cache, "withdrawn words", ex=60)
        async with AsyncSession(async_engine) as db:
            async with db.begin():
                await db.execute(text("SELECT 1"))
                events.arm_news_changed(db, owner)
                assert await redis.get(scoped.cache) is not None
            await wait_all_background_tasks()
        assert seen == [owner]
    finally:
        await redis.delete(scoped.cache, scoped.generation)


async def test_every_locale_withdrawn_and_old_generation_cannot_write_back() -> None:
    owner, peer = uuid4(), uuid4()
    redis = await get_redis_cache()
    scoped = [
        section_keys(user_id=owner, language=language, section="news", cache_section="news")
        for language in SUPPORTED_LANGUAGES
    ]
    peer_keys = section_keys(user_id=peer, language="fr", section="news", cache_section="news")
    created = [key for group in scoped for key in (group.cache, group.last_good, group.marker)]
    try:
        for key in [*created, peer_keys.cache]:
            await redis.set(key, "withdrawn words", ex=60)
        before = await read_generation(scoped[0].generation)
        await invalidate_news_card(owner)
        assert await redis.mget(created) == [None] * len(created)
        assert await redis.get(peer_keys.cache) is not None
        await persist_live_outcome(
            "news",
            CardSection(status=CardStatus.EMPTY, generated_at=datetime.now(UTC)),
            keys=scoped[0],
            ttl=60,
            generation=before,
        )
        assert await redis.get(scoped[0].cache) is None
        assert await read_generation(scoped[0].generation) != before
        assert 0 < await redis.ttl(scoped[0].generation)
    finally:
        await redis.delete(*created, peer_keys.cache, scoped[0].generation)
