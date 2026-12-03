"""Concurrent preference edits preserve the winner and reject stale intent."""

import asyncio
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.exceptions import BaseAPIException
from src.domains.news.preferences import NewsPreferencesService
from src.domains.news.repository import NewsRepository
from src.domains.news.schemas import NewsPreferencesPatch
from src.domains.news.sources_service import NewsSourcesService
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.news.test_storage import NOW, candidate, person

pytestmark = pytest.mark.integration


async def test_disabling_collection_revokes_only_that_accounts_inflight_source_claim(
    db_session: AsyncSession,
) -> None:
    owner, other = await person(db_session), await person(db_session)
    preferences = NewsPreferencesService(db_session)
    await preferences.save_preferences(
        owner.id, NewsPreferencesPatch(enabled=True), expected_version=0
    )
    source = await NewsSourcesService(db_session).subscribe_source(
        owner.id, candidate(), command_id=uuid4()
    )
    foreign = await NewsSourcesService(db_session).subscribe_source(
        other.id, candidate(), command_id=uuid4()
    )
    repo = NewsRepository(db_session)
    claim = await repo.claim_source(source.source_id, now=NOW)
    other_claim = await repo.claim_source(foreign.source_id, now=NOW)
    assert claim is not None and other_claim is not None
    await preferences.save_preferences(
        owner.id, NewsPreferencesPatch(enabled=False), expected_version=1
    )
    assert not (await repo.apply_article_batch(claim, candidate().feed, fetched_at=NOW)).accepted
    assert (await repo.apply_article_batch(other_claim, candidate().feed, fetched_at=NOW)).accepted


async def test_partial_edits_preserve_choices_and_null_frequency_is_explicit_manual(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    service = NewsPreferencesService(db_session)
    first = await service.save_preferences(
        owner.id, NewsPreferencesPatch(enabled=True, digest_enabled=True), expected_version=0
    )
    assert first.version == 1 and first.enabled and first.digest_enabled
    second = await service.save_preferences(
        owner.id, NewsPreferencesPatch(frequency_minutes=None), expected_version=1
    )
    assert second.enabled and second.digest_enabled and second.frequency_minutes is None
    assert await service.read_preferences(owner.id) == second
    with pytest.raises(BaseAPIException) as stale:
        await service.save_preferences(
            owner.id, NewsPreferencesPatch(enabled=False), expected_version=1
        )
    assert stale.value.status_code == 409
    assert (await service.read_preferences(owner.id)).enabled


async def test_two_first_edits_cannot_overwrite_each_other(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)

    async def write(enabled: bool) -> int:
        async with AsyncSession(async_engine) as db:
            try:
                await NewsPreferencesService(db).save_preferences(
                    owner, NewsPreferencesPatch(enabled=enabled), expected_version=0
                )
                await db.commit()
                return 200
            except BaseAPIException as error:
                await db.rollback()
                return error.status_code

    assert sorted(await asyncio.gather(write(True), write(False))) == [200, 409]
    async with AsyncSession(async_engine) as db:
        saved = await NewsPreferencesService(db).read_preferences(owner)
        assert saved.version == 1


async def test_reading_default_preferences_performs_no_write(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        saved = await NewsPreferencesService(db).read_preferences(owner)
        assert saved.version == 0 and not saved.enabled
        assert not db.new and not db.dirty
