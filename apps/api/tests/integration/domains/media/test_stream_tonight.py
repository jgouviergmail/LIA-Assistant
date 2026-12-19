"""Home consumes committed personal choices and a real immutable Redis generation."""

import json
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.domains.briefing import media_card
from src.domains.media import person_tonight, stream_tonight, tonight
from src.domains.media.preferences import update_preferences
from src.domains.media.schemas import MediaPreferencesUpdate
from src.domains.media.stream_admission import AdmissionAuthority
from src.domains.media.stream_cache import publish_snapshot
from src.domains.media.stream_jobs import StreamJobKey
from src.domains.media.stream_models import StreamSnapshot
from src.domains.media.stream_platforms import PlatformKey
from src.domains.media.tv_airings import GuideAirings
from src.domains.media.watchlist import keep_work
from src.domains.media.works import WorkKind, WorkRef, WorkSnapshot
from tests.helpers.committed_users import commit_owner
from tests.redis_test_url import validated_test_redis_url
from tests.unit.domains.media.test_stream_selection import _work
from tests.unit.domains.media.tonight_doubles import install_tonight_reads

pytestmark = pytest.mark.integration


async def test_home_personalizes_only_from_its_owner_after_committing_sql(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = await commit_owner(async_engine, committed_user_ids)
    second = await commit_owner(async_engine, committed_user_ids)
    active: ContextVar[bool] = ContextVar("stream_home_sql_active", default=False)

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            token = active.set(True)
            try:
                yield db
                await db.commit()
            except BaseException:
                await db.rollback()
                raise
            finally:
                active.reset(token)

    async with session() as db:
        await update_preferences(
            db,
            first,
            "fr",
            MediaPreferencesUpdate(
                country="FR",
                stream_kind="tv",
                favorite_stream_platforms=[PlatformKey.NETFLIX],
                favorite_stream_tv_genres=[18],
            ),
            known_stream_genres={"tv": frozenset({18})},
        )
        kinds: tuple[WorkKind, ...] = ("movie", "tv")
        for kind in kinds:
            await keep_work(
                db, first, WorkSnapshot(ref=WorkRef(kind=kind, tmdb_id=42), title="Kept")
            )
    real_read = tonight.read_stream_tonight
    reads = install_tonight_reads(monkeypatch)

    def sql_closed() -> None:
        assert not active.get(), "No personal SQL session may surround a source read"

    reads["on_read"] = sql_closed
    monkeypatch.setattr(tonight, "read_stream_tonight", real_read)
    # The person's evening is the section's own door's to read; the airings door stays
    # the card's.
    monkeypatch.setattr(person_tonight, "get_db_context", session)
    monkeypatch.setattr(person_tonight, "is_capability_enabled", AsyncMock(return_value=True))
    monkeypatch.setattr(
        media_card,
        "airings_of",
        AsyncMock(
            return_value=GuideAirings(films={}, covered_until=datetime.now(UTC) + timedelta(days=2))
        ),
    )
    now = datetime.now(UTC)
    monkeypatch.setattr(person_tonight, "now_utc", lambda: now)
    works = [
        _work(42, "tv", genres=(18,)),
        _work(42),
        _work(7, "tv", popularity=100),
        _work(9, popularity=100),
    ]
    for index, work in enumerate(works):
        assert work.availability is not None
        works[index] = work.model_copy(
            update={
                "availability": work.availability.model_copy(
                    update={"observed_at": now, "expires_at": now + timedelta(hours=1)}
                )
            }
        )
    url = validated_test_redis_url(os.environ.get("TEST_REDIS_URL"))
    assert url is not None
    async with Redis.from_url(url, decode_responses=True) as cache:

        async def cache_read() -> Redis:
            sql_closed()
            return cache

        monkeypatch.setattr(stream_tonight, "get_redis_cache", cache_read)
        authority = AdmissionAuthority(cache, namespace=f"media:tmdb:proof:{uuid4()}")
        await authority.enqueue(
            StreamJobKey(kind="catalogue", country="FR", language="fr", source=str(uuid4()))
        )
        state = json.loads(await cache.get(authority.state_key))
        state["ready_after"] = 0
        await cache.set(authority.state_key, json.dumps(state), ex=60)
        owner = await authority.take()
        assert owner is not None
        snapshot = StreamSnapshot(
            country="FR",
            language="fr",
            generation=f"{owner.epoch}:{owner.fence}",
            published_at=now,
            works=tuple(works),
        )
        assert await publish_snapshot(authority, owner, snapshot)
        await authority.settle(owner, "succeeded")
        selected = await media_card.fetch_media(user_id=first, language="fr")
        assert [pick.work.ref for pick in selected.stream.picks] == [WorkRef(kind="tv", tmdb_id=42)]
        assert selected.stream.picks[0].source == "kept"
        unrelated = await media_card.fetch_media(user_id=second, language="fr")
        assert [pick.work.ref for pick in unrelated.stream.picks] == [
            WorkRef(kind="movie", tmdb_id=9),
            WorkRef(kind="tv", tmdb_id=7),
        ]
        assert all(pick.source == "selection" for pick in unrelated.stream.picks)
        assert selected.stream.fresh_until == unrelated.stream.fresh_until == snapshot.fresh_until
