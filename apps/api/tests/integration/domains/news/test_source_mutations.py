"""Concurrent source creation and edits preserve one private authority."""

import asyncio
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.exceptions import BaseAPIException
from src.domains.news.article_states import NewsReading
from src.domains.news.contracts import NewsSourceKind
from src.domains.news.models import NewsArticleState, NewsSource, NewsSubscription
from src.domains.news.repository import NewsRepository
from src.domains.news.schemas import NewsReadPatch, NewsSubscriptionPatch
from src.domains.news.sources_service import NewsSourcesService
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_storage import NOW, candidate, person

pytestmark = pytest.mark.integration


async def test_replacing_a_catalogue_selection_removes_only_the_owners_old_read_choices(
    db_session: AsyncSession,
) -> None:
    owner, other = await person(db_session), await person(db_session)
    source = NewsSource(public_url=candidate().url, kind=NewsSourceKind.RSS)
    db_session.add(source)
    await db_session.flush()
    selected = NewsSubscription(user_id=owner.id, source_id=source.id)
    db_session.add_all([selected, NewsSubscription(user_id=other.id, source_id=source.id)])
    await db_session.flush()
    repo = NewsRepository(db_session)
    claim = await repo.claim_source(source.id, now=NOW)
    assert claim is not None
    reference = (await repo.apply_article_batch(claim, candidate().feed, fetched_at=NOW)).revisions[
        0
    ]
    reading = NewsReading(db_session)
    await reading.set_state(owner.id, reference, NewsReadPatch(read=True), expected_version=0)
    await reading.set_state(other.id, reference, NewsReadPatch(read=True), expected_version=0)
    await NewsSourcesService(db_session).replace_source(
        owner.id, selected.id, candidate(path="/new"), expected_version=1
    )
    rows = (await db_session.scalars(select(NewsArticleState.user_id))).all()
    assert list(rows) == [other.id]
    assert (await repo.read_article(other.id, reference)).title == "First report"


async def test_two_creations_compare_normalized_addresses_under_one_owner_fence(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)

    async def create() -> UUID:
        async with AsyncSession(async_engine) as db:
            row = await NewsSourcesService(db).subscribe_source(
                owner, candidate(), command_id=uuid4()
            )
            identity = row.id
            await db.commit()
            return identity

    first, second = await asyncio.gather(create(), create())
    assert first == second
    async with AsyncSession(async_engine) as db:
        assert (
            await db.scalar(
                select(func.count()).select_from(NewsSource).where(NewsSource.user_id == owner)
            )
            == 1
        )


async def test_pause_fences_an_already_claimed_private_collection(db_session: AsyncSession) -> None:
    owner = await person(db_session)
    service = NewsSourcesService(db_session)
    row = await service.subscribe_source(owner.id, candidate(), command_id=uuid4())
    repo = NewsRepository(db_session)
    claim = await repo.claim_source(row.source_id, now=NOW)
    assert claim is not None
    await service.update_subscription(
        owner.id, row.id, NewsSubscriptionPatch(paused=True), expected_version=1
    )
    assert not (await repo.apply_article_batch(claim, candidate().feed, fetched_at=NOW)).accepted
    with pytest.raises(BaseAPIException) as refusal:
        await service.update_subscription(
            owner.id, row.id, NewsSubscriptionPatch(paused=False), expected_version=1
        )
    assert refusal.value.status_code == 409


async def test_two_address_edits_cannot_leave_orphans_or_overwrite_the_winner(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        subscription = await NewsSourcesService(db).subscribe_source(
            owner, candidate(), command_id=uuid4()
        )
        identity = subscription.id
        await db.commit()

    async def edit(path: str) -> int:
        async with AsyncSession(async_engine) as db:
            try:
                await NewsSourcesService(db).replace_source(
                    owner, identity, candidate(path=path), expected_version=1
                )
                await db.commit()
                return 200
            except BaseAPIException as error:
                await db.rollback()
                return error.status_code

    assert sorted(await asyncio.gather(edit("/a"), edit("/b"))) == [200, 409]
    async with AsyncSession(async_engine) as db:
        assert (
            await db.scalar(
                select(func.count()).select_from(NewsSource).where(NewsSource.user_id == owner)
            )
            == 1
        )
        current = await db.get(NewsSubscription, identity)
        assert current is not None and current.version == 2
