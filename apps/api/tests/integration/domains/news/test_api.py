"""HTTP News contracts retain archives, enforce ownership and never generate on passive reads."""

import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4, uuid5

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.security.utils import encrypt_data
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.news.call_receipts import NewsCallReceipts
from src.domains.news.image_router import router as image_router
from src.domains.news.job_models import NewsJob
from src.domains.news.job_state import NewsOperation, NewsWorkClass
from src.domains.news.models import NewsArticleState
from src.domains.news.read_router import router as read_router
from src.domains.news.router import router as act_router
from src.domains.news.work_policy import work_allowed
from src.domains.system_settings.models import SystemSetting, SystemSettingKey
from src.domains.system_settings.registry import invalidate_setting_cache
from src.domains.users.models import User
from src.infrastructure.scheduler.news_accounting import reconcile_news_call
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_budget import priced_news
from tests.integration.domains.news.test_native_receipts import dispatched, usage
from tests.integration.domains.news.test_queries import projected

pytestmark = pytest.mark.integration
__all__ = ["priced_news"]


async def test_topic_creation_replay_cannot_duplicate_or_rewrite_a_rule(
    news_http: tuple[httpx.AsyncClient, UUID],
) -> None:
    client, owner = news_http
    identity = str(uuid4())
    body = {
        "command_id": identity,
        "expected_version": 0,
        "rules": {"label": "Solar", "include": ["sun"]},
    }
    first = await client.post("/news/topics", json=body)
    assert first.status_code == 201
    assert first.json()["id"] == str(uuid5(owner, identity))
    replay = await client.post("/news/topics", json=body)
    assert replay.status_code == 201 and replay.json() == first.json()
    changed = await client.post("/news/topics", json={**body, "rules": {"label": "Other"}})
    assert changed.status_code == 409
    rows = (await client.get("/news/topics")).json()
    assert len(rows) == 1 and rows[0]["rules"]["label"] == "Solar"


@pytest_asyncio.fixture
async def news_http(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> AsyncIterator[tuple[httpx.AsyncClient, UUID]]:
    owner = await commit_owner(async_engine, committed_user_ids)
    await invalidate_setting_cache(SystemSettingKey.CAPABILITY_NEWS_ENABLED)
    async with AsyncSession(async_engine) as db:
        user = await db.get(User, owner)
        assert user is not None
        user.language = "fr"
        await db.commit()
        await db.refresh(user)
        db.expunge(user)
    app = FastAPI()
    app.include_router(read_router)
    app.include_router(image_router)
    app.include_router(act_router)

    async def authenticate() -> User:
        return user

    app.dependency_overrides[get_current_active_session_for_stream] = authenticate
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://news.test"
    ) as client:
        yield client, owner
    await invalidate_setting_cache(SystemSettingKey.CAPABILITY_NEWS_ENABLED)


async def test_archive_reads_are_passive_with_news_disabled_and_never_leak_original_words(
    news_http: tuple[httpx.AsyncClient, UUID],
    async_engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, owner = news_http
    monkeypatch.setattr(settings, "news_enabled", False)
    async with AsyncSession(async_engine) as db:
        ref, _ = await projected(db, owner, 0, None, observed_at=datetime.now(UTC))
        await db.commit()
    page = await client.post("/news/query", json={"limit": 1})
    assert page.json()["language"] == "fr"
    assert page.status_code == 200 and page.json()["total"] == 1
    article = await client.get(f"/news/articles/{ref.article_id}")
    assert article.status_code == 200 and article.json()["metadata"] is None
    assert "Original must never leak" not in article.text + page.text
    assert (await client.get(f"/news/articles/{uuid4()}")).status_code == 404
    async with AsyncSession(async_engine) as db:
        assert (
            await db.scalar(
                select(func.count()).select_from(NewsJob).where(NewsJob.user_id == owner)
            )
            == 0
        )
        assert (
            await db.scalar(
                select(func.count())
                .select_from(NewsArticleState)
                .where(NewsArticleState.user_id == owner)
            )
            == 0
        )


async def test_http_state_conflict_preserves_newer_choice_and_filters_are_validated(
    news_http: tuple[httpx.AsyncClient, UUID], async_engine: AsyncEngine
) -> None:
    client, owner = news_http
    async with AsyncSession(async_engine) as db:
        ref, _ = await projected(db, owner, 0, "Titre disponible", observed_at=datetime.now(UTC))
        await db.commit()
    path = f"/news/articles/{ref.article_id}/state"
    command = {"revision_id": str(ref.revision_id), "expected_version": 0, "patch": {"read": True}}
    first = await client.patch(path, json=command)
    assert first.status_code == 200 and first.json()["version"] == 1
    stale = await client.patch(path, json={**command, "patch": {"read": False}})
    assert stale.status_code == 409
    assert (await client.post("/news/query", json={"read": "read"})).json()["total"] == 1
    assert (await client.post("/news/query", json={"limit": 100000})).status_code == 422


async def test_dynamic_operator_switch_refuses_spend_even_when_deployment_flag_remains_on(
    news_http: tuple[httpx.AsyncClient, UUID],
    async_engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, owner = news_http
    monkeypatch.setattr(settings, "news_enabled", True)
    # Keep a real cached allow while SQL authority changes; the fresh route guard must win.
    assert await is_capability_enabled(PlatformCapability.NEWS)
    async with AsyncSession(async_engine) as db:
        assert await work_allowed(
            db, owner, NewsOperation.TRANSLATE_BODY, NewsWorkClass.INTERACTIVE
        )
        row = SystemSetting(key=SystemSettingKey.CAPABILITY_NEWS_ENABLED, value="false")
        db.add(row)
        await db.commit()
    try:
        async with AsyncSession(async_engine) as db:
            assert not await work_allowed(
                db, owner, NewsOperation.TRANSLATE_BODY, NewsWorkClass.INTERACTIVE
            )
        response = await client.post(
            "/news/sources/discover", json={"url": "https://example.test/"}
        )
        assert response.status_code == 403
        assert (await client.get("/news/preferences")).status_code == 200
        limits = await client.get("/news/limits")
        assert limits.status_code == 200
        assert limits.json()["sources"] == settings.news_sources_max
    finally:
        async with AsyncSession(async_engine) as db:
            stored = await db.scalar(
                select(SystemSetting).where(
                    SystemSetting.key == SystemSettingKey.CAPABILITY_NEWS_ENABLED
                )
            )
            if stored is not None:
                await db.delete(stored)
                await db.commit()


def discovery_token(
    owner: UUID, *, expired: bool = False, url: str = "https://example.test/rss"
) -> str:
    """Independent wire fixture: no provider or production receipt constructor involved."""
    return encrypt_data(
        json.dumps(
            {
                "owner": str(owner),
                "url": url,
                "kind": "rss",
                "expires_at": (
                    datetime.now(UTC) + timedelta(minutes=-1 if expired else 10)
                ).isoformat(),
            }
        )
    )


async def test_discovery_expiry_does_not_destroy_committed_command_replay(
    news_http: tuple[httpx.AsyncClient, UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, owner = news_http
    monkeypatch.setattr(settings, "news_enabled", True)
    command = str(uuid4())
    first = await client.post(
        "/news/sources", json={"receipt": discovery_token(owner), "command_id": command}
    )
    assert first.status_code == 201
    expired = discovery_token(owner, expired=True)
    replay = await client.post("/news/sources", json={"receipt": expired, "command_id": command})
    assert replay.status_code == 201 and replay.json()["id"] == first.json()["id"]
    fresh_command = await client.post(
        "/news/sources", json={"receipt": expired, "command_id": str(uuid4())}
    )
    assert fresh_command.status_code == 409
    changed = await client.post(
        "/news/sources",
        json={
            "receipt": discovery_token(owner, url="https://other.test/rss"),
            "command_id": command,
        },
    )
    assert changed.status_code == 409
    foreign = await client.post(
        "/news/sources", json={"receipt": discovery_token(uuid4()), "command_id": command}
    )
    assert foreign.status_code == 404
    corrupt = await client.post(
        "/news/sources", json={"receipt": "invalid", "command_id": str(uuid4())}
    )
    assert corrupt.status_code == 422


async def test_job_reports_known_partial_usage_and_keeps_its_unresolved_commitment(
    news_http: tuple[httpx.AsyncClient, UUID], async_engine: AsyncEngine, priced_news: None
) -> None:
    client, owner = news_http
    job_id, call_id = await dispatched(async_engine, owner)
    batch = await usage(owner, job_id)
    async with AsyncSession(async_engine) as db:
        await NewsCallReceipts(db).receive(call_id, batch, complete=False)
        await db.commit()
    pending = (await client.get(f"/news/jobs/{job_id}")).json()
    assert pending["usage"]["reported_eur"] == "0.03"
    assert pending["usage"]["billed_eur"] == "0"
    assert pending["usage"]["input_tokens"] == 11 and pending["usage"]["output_tokens"] == 7
    assert pending["usage"]["final"] is False
    assert not await reconcile_news_call(call_id)
    applied = (await client.get(f"/news/jobs/{job_id}")).json()
    assert applied["usage"]["billed_eur"] == "0.03"
    assert applied["usage"]["final"] is False
    assert applied["reserved_eur"] == pending["reserved_eur"]
