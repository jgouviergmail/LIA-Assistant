"""Manual refresh is durable, replayable and respects publisher backpressure without automatic opt-in."""

from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.news.collection_repository import NewsCollectionRepository
from src.domains.news.manual_refresh import request_refresh
from src.domains.news.models import NewsSource, NewsSubscription
from src.domains.news.sources_service import NewsSourcesService
from src.infrastructure.web_content.fetch import FetchOutcome, FetchResult
from tests.integration.domains.news.test_storage import NOW, candidate, person

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("autoflush", [False, True])
async def test_manual_without_preferences_is_claimed_once_and_same_command_never_requeues(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch, autoflush: bool
) -> None:
    db_session.autoflush = autoflush
    monkeypatch.setattr(settings, "news_enabled", True)
    owner = await person(db_session)
    sub = await NewsSourcesService(db_session).subscribe_source(
        owner.id, candidate(), command_id=uuid4()
    )
    command = uuid4()
    await request_refresh(db_session, owner.id, sub.id, command_id=command, now=NOW)
    collection = NewsCollectionRepository(db_session)
    work = await collection.claim_next(now=NOW)
    assert work is not None
    assert await collection.claim_next(now=NOW) is None
    assert await collection.finish(
        work, FetchResult(FetchOutcome.OK, candidate().url), candidate().feed, now=NOW
    )
    await request_refresh(
        db_session, owner.id, sub.id, command_id=command, now=NOW + timedelta(minutes=2)
    )
    assert await collection.claim_next(now=NOW + timedelta(minutes=2)) is None


async def test_manual_refresh_preserves_retry_after_and_cancelled_claim_remains_due(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "news_enabled", True)
    owner = await person(db_session)
    sub = await NewsSourcesService(db_session).subscribe_source(
        owner.id, candidate(), command_id=uuid4()
    )
    source = await db_session.get(NewsSource, sub.source_id)
    assert source is not None
    source.next_attempt_at = NOW + timedelta(hours=1)
    await request_refresh(db_session, owner.id, sub.id, command_id=uuid4(), now=NOW)
    collection = NewsCollectionRepository(db_session)
    assert await collection.claim_next(now=NOW) is None
    work = await collection.claim_next(now=NOW + timedelta(hours=1))
    assert work is not None
    await collection.abandon(work.claim)
    await db_session.flush()
    retry = await collection.claim_next(now=NOW + timedelta(hours=2))
    assert retry is not None and retry.claim.token != work.claim.token


async def test_catalogue_refresh_after_original_requester_unsubscribed_is_not_stranded(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "news_enabled", True)
    first, second = await person(db_session), await person(db_session)
    source = NewsSource(public_url=candidate().url, kind=candidate().feed.kind)
    db_session.add(source)
    await db_session.flush()
    subs = [NewsSubscription(user_id=owner.id, source_id=source.id) for owner in (first, second)]
    db_session.add_all(subs)
    await db_session.flush()
    await request_refresh(db_session, first.id, subs[0].id, command_id=uuid4(), now=NOW)
    await NewsSourcesService(db_session).unsubscribe(first.id, subs[0].id, expected_version=1)
    await request_refresh(db_session, second.id, subs[1].id, command_id=uuid4(), now=NOW)
    work = await NewsCollectionRepository(db_session).claim_next(now=NOW)
    assert work is not None and work.claim.source_id == source.id
