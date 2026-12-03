"""Read choices belong to a person and a shown revision, never to an automatic preview."""

from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import BaseAPIException
from src.domains.news.article_states import NewsReading
from src.domains.news.repository import NewsRepository
from src.domains.news.schemas import NewsReadPatch
from src.domains.news.sources_service import NewsSourcesService
from tests.integration.domains.news.test_storage import NOW, candidate, person

pytestmark = pytest.mark.integration


async def test_reading_is_explicit_versioned_and_keeps_the_revision_that_was_read(
    db_session: AsyncSession,
) -> None:
    owner, stranger = await person(db_session), await person(db_session)
    subscription = await NewsSourcesService(db_session).subscribe_source(
        owner.id, candidate(), command_id=uuid4()
    )
    repo = NewsRepository(db_session)
    claim = await repo.claim_source(subscription.source_id, now=NOW)
    assert claim is not None
    original = (await repo.apply_article_batch(claim, candidate().feed, fetched_at=NOW)).revisions[
        0
    ]
    reading = NewsReading(db_session)
    assert await reading.read_state(owner.id, original) is None
    await repo.read_article(owner.id, original)
    assert await reading.read_state(owner.id, original) is None
    state = await reading.set_state(
        owner.id, original, NewsReadPatch(read=True), expected_version=0
    )
    assert state.read_revision_id == original.revision_id and state.version == 1
    claim = await repo.claim_source(subscription.source_id, now=NOW)
    assert claim is not None
    correction = (
        await repo.apply_article_batch(claim, candidate(title="Correction").feed, fetched_at=NOW)
    ).revisions[0]
    current = await reading.read_state(owner.id, correction)
    assert current is not None and current.read_revision_id != correction.revision_id
    with pytest.raises(BaseAPIException) as stale:
        await reading.set_state(
            owner.id, correction, NewsReadPatch(hidden=True), expected_version=0
        )
    assert stale.value.status_code == 409
    with pytest.raises(BaseAPIException) as foreign:
        await reading.set_state(stranger.id, original, NewsReadPatch(read=True), expected_version=0)
    assert foreign.value.status_code == 404
    state = await reading.set_state(
        owner.id, correction, NewsReadPatch(read=False, hidden=True), expected_version=1
    )
    assert state.read_revision_id is None and state.hidden and state.version == 2
