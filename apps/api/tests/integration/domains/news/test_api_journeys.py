"""Real HTTP source management and kept-article journeys, across the database/session boundary."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.news.job_state import NewsJobReceipt, NewsJobState
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.news.sources.discovery import DiscoveryPolicy, DiscoveryResult
from src.domains.news.translation.schemas import NewsContentRef, NewsReadContext, TranslationPart
from src.domains.news.translation.service import ensure_translation
from tests.integration.domains.news.test_api import discovery_token, news_http
from tests.integration.domains.news.test_queries import projected
from tests.integration.domains.news.test_storage import candidate
from tests.integration.domains.news.test_translation_jobs import article, translation_tariff

pytestmark = pytest.mark.integration
__all__ = ["news_http", "translation_tariff"]


async def test_source_discovery_management_and_explicit_topics_share_the_owned_http_contract(
    news_http: tuple[httpx.AsyncClient, UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    client, owner = news_http
    monkeypatch.setattr(settings, "news_enabled", True)

    async def discover(url: str, *, policy: DiscoveryPolicy) -> DiscoveryResult:
        return DiscoveryResult("multiple", (candidate(), candidate(path="/other")), 2)

    monkeypatch.setattr("src.domains.news.discovery_receipts.discover_source", discover)
    preview = await client.post("/news/sources/discover", json={"url": "https://example.test/"})
    assert preview.status_code == 200 and len(preview.json()["candidates"]) == 2
    chosen = preview.json()["candidates"][1]
    created = await client.post(
        "/news/sources", json={"receipt": chosen["receipt"], "command_id": str(uuid4())}
    )
    assert created.status_code == 201 and created.json()["url"] == chosen["url"]
    source_id = created.json()["id"]
    preferences = await client.patch(
        "/news/preferences",
        json={
            "expected_version": 0,
            "patch": {"enabled": True, "frequency_minutes": settings.news_refresh_minutes},
        },
    )
    assert preferences.status_code == 200 and preferences.json()["version"] == 1
    renamed = await client.patch(
        f"/news/sources/{source_id}",
        json={"expected_version": 1, "patch": {"label": "Mon journal", "paused": True}},
    )
    assert renamed.status_code == 200 and renamed.json()["paused"]
    assert (await client.get("/news/sources")).json()[0]["label"] == "Mon journal"
    refresh = await client.post(
        f"/news/sources/{source_id}/refresh", json={"command_id": str(uuid4())}
    )
    assert refresh.status_code == 202 and refresh.json()["refresh_requested_at"] is not None
    topic = await client.post(
        "/news/topics",
        json={
            "command_id": str(uuid4()),
            "expected_version": 0,
            "rules": {"label": "Science", "include": ["solaire"], "subscription_ids": [source_id]},
        },
    )
    assert topic.status_code == 201
    topic_id = topic.json()["id"]
    assert len((await client.get("/news/topics")).json()) == 1
    changed = await client.put(
        f"/news/topics/{topic_id}",
        json={"expected_version": 1, "rules": {"label": "Climat", "include": ["climat"]}},
    )
    assert changed.status_code == 200 and changed.json()["version"] == 2
    assert (
        await client.delete(f"/news/topics/{topic_id}", params={"expected_version": 1})
    ).status_code == 409
    assert (
        await client.delete(f"/news/topics/{topic_id}", params={"expected_version": 2})
    ).status_code == 204
    replaced = await client.put(
        f"/news/sources/{source_id}/address",
        json={
            "expected_version": 2,
            "receipt": discovery_token(owner, url="https://replacement.test/rss"),
        },
    )
    assert replaced.status_code == 200 and replaced.json()["version"] == 3
    assert (
        await client.delete(f"/news/sources/{source_id}", params={"expected_version": 3})
    ).status_code == 204
    assert (await client.get("/news/sources")).json() == []


async def test_retained_reader_survives_unsubscribe_and_disabled_capability(
    news_http: tuple[httpx.AsyncClient, UUID],
    async_engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, owner = news_http
    monkeypatch.setattr(settings, "news_enabled", True)
    async with AsyncSession(async_engine) as db:
        ref, subscription = await projected(
            db, owner, 0, "Compte rendu traduit", observed_at=datetime.now(UTC)
        )
        sub_id = subscription.id
        await db.commit()
    read = await client.get(
        f"/news/articles/{ref.article_id}", params={"revision_id": str(ref.revision_id)}
    )
    assert read.status_code == 200 and read.json()["metadata"]["title"] == "Compte rendu traduit"
    saved = await client.post(
        "/news/saved", json={"article_id": str(ref.article_id), "revision_id": str(ref.revision_id)}
    )
    assert saved.status_code == 201
    identity = saved.json()["id"]
    assert (
        await client.delete(f"/news/sources/{sub_id}", params={"expected_version": 1})
    ).status_code == 204
    monkeypatch.setattr(settings, "news_enabled", False)
    copy = await client.get(f"/news/saved/{identity}")
    assert copy.status_code == 200 and copy.json()["metadata"]["title"] == "Compte rendu traduit"
    assert copy.json()["preparations"]["metadata"]["has_view"]
    assert (await client.get(f"/news/articles/{ref.article_id}")).status_code == 404
    assert (await client.delete(f"/news/saved/{identity}")).status_code == 204
    assert (await client.get(f"/news/saved/{identity}")).status_code == 404


async def test_translation_command_returns_observable_owned_job_without_model_dispatch(
    news_http: tuple[httpx.AsyncClient, UUID], async_engine: AsyncEngine, translation_tariff: None
) -> None:
    client, owner = news_http
    ref = await article(async_engine, owner)
    prepared = await client.post(
        "/news/translations",
        json={"ref": ref.model_dump(mode="json"), "part": "metadata", "command_id": str(uuid4())},
    )
    assert prepared.status_code == 202
    identity = prepared.json()["job_id"]
    observed = await client.get(f"/news/jobs/{identity}")
    assert observed.status_code == 200 and observed.json()["state"] == "queued"
    assert observed.json()["usage"]["reported_eur"] == "0"
    assert not observed.json()["usage"]["final"]
    assert (await client.get(f"/news/jobs/{uuid4()}")).status_code == 404


async def test_translation_response_does_not_mix_old_admission_with_new_settlement(
    news_http: tuple[httpx.AsyncClient, UUID],
    async_engine: AsyncEngine,
    translation_tariff: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, owner = news_http
    ref = await article(async_engine, owner)

    async def completed_before_response(
        context: NewsReadContext,
        ref: NewsContentRef,
        *,
        part: TranslationPart,
        command_id: UUID,
        retry_refused: bool,
        replaces_uncertain_job: UUID | None,
    ) -> NewsJobReceipt:
        admission = await ensure_translation(
            context,
            ref,
            part=part,
            command_id=command_id,
            retry_refused=retry_refused,
            replaces_uncertain_job=replaces_uncertain_job,
        )
        async with AsyncSession(async_engine) as db:
            repository = NewsJobsRepository(db)
            claim = await repository.claim_job(admission.job_id, now=datetime.now(UTC))
            assert claim is not None
            assert await repository.settle_job(claim, NewsJobState.CANCELLED, now=datetime.now(UTC))
            await db.commit()
        return admission

    monkeypatch.setattr("src.domains.news.router.ensure_translation", completed_before_response)
    prepared = await client.post(
        "/news/translations",
        json={"ref": ref.model_dump(mode="json"), "part": "metadata", "command_id": str(uuid4())},
    )
    assert prepared.status_code == 202
    assert prepared.json()["state"] == "cancelled"
    assert prepared.json()["reserved_eur"] == "0"
    assert prepared.json()["usage"]["final"]
