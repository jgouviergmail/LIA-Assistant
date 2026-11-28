"""The authenticated preview, including its limiter, returns SQL before weather IO."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core import session_dependencies
from src.core.dependencies import get_db
from src.domains.feature_switches import guard
from src.domains.users.models import User
from src.domains.weather_alerts import router
from src.domains.weather_alerts.schemas import PreviewPlaceState, WeatherAlertPreviewResponse
from src.infrastructure.cache.session_store import SessionStore
from tests.helpers.committed_account_session import async_session as async_session
from tests.redis_test_url import validated_test_redis_url

pytestmark = pytest.mark.integration


async def test_cookie_authentication_and_rate_limit_hold_no_transaction_during_preview(
    async_session: AsyncSession,
    async_engine: AsyncEngine,
    test_user: User,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = test_user.id
    await async_session.commit()

    @asynccontextmanager
    async def owned_session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(async_engine, expire_on_commit=False) as db:
            try:
                yield db
                await db.commit()
            except BaseException:
                await db.rollback()
                raise

    async def request_session() -> AsyncIterator[AsyncSession]:
        async with owned_session() as db:
            yield db

    async def weather_read(user_id: UUID) -> WeatherAlertPreviewResponse:
        assert user_id == owner
        async with async_engine.connect() as observer:
            held = await observer.scalar(
                text(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                    "AND pid <> pg_backend_pid() AND state = 'idle in transaction'"
                )
            )
        assert held == 0, "Authentication kept a transaction across the weather read"
        return WeatherAlertPreviewResponse(
            triggers=[], home=PreviewPlaceState.NO_PLACE, position=PreviewPlaceState.NO_PLACE
        )

    monkeypatch.setattr(session_dependencies, "get_db_context", owned_session)
    monkeypatch.setattr(guard, "is_capability_enabled", AsyncMock(return_value=True))
    monkeypatch.setattr(router, "preview_weather_alerts", weather_read)
    app = FastAPI()
    app.include_router(router.router)
    app.dependency_overrides[get_db] = request_session
    redis_url = validated_test_redis_url(os.environ.get("TEST_REDIS_URL"))
    if redis_url is None:
        pytest.fail("The preview's session store requires an explicit disposable TEST_REDIS_URL")
    redis = Redis.from_url(redis_url)
    store = SessionStore(redis)
    app.dependency_overrides[session_dependencies.get_session_store] = lambda: store
    session = await store.create_session(str(owner))
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://review",
            cookies={"lia_session": session.session_id},
        ) as client:
            response = await client.post("/weather-alerts/preview")
        assert response.status_code == 200
    finally:
        await store.delete_session(session.session_id)
        await redis.aclose()
