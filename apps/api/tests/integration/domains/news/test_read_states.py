"""Read choices belong to a person and a shown revision, never to an automatic preview."""

from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import BaseAPIException
from src.domains.news.article_states import NewsReading
from src.domains.news.contracts import NewsArticleRef
from src.domains.news.repository import NewsRepository
from src.domains.news.schemas import NewsReadPatch
from src.domains.news.sources.models import ParsedFeed
from src.domains.news.sources.parsing import parse_public_feed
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


def _feed(*items: tuple[str, str], at: datetime) -> ParsedFeed:
    """A feed of undated items, each by its identity and its title."""
    entries = "".join(
        f"<item><guid>{guid}</guid><title>{title}</title></item>" for guid, title in items
    )
    return parse_public_feed(
        f"<rss><channel><title>Reports</title>{entries}</channel></rss>".encode(),
        source_url=candidate().url,
        fetched_at=at,
    )


async def _collect(
    repo: NewsRepository, source_id: UUID, *items: tuple[str, str], at: datetime
) -> tuple[NewsArticleRef, ...]:
    claim = await repo.claim_source(source_id, now=NOW)
    assert claim is not None
    return (await repo.apply_article_batch(claim, _feed(*items, at=at), fetched_at=at)).revisions


async def test_marking_all_read_reads_what_the_feed_listed_once_and_nothing_else(
    db_session: AsyncSession,
) -> None:
    owner, stranger = await person(db_session), await person(db_session)
    sources = NewsSourcesService(db_session)
    mine = await sources.subscribe_source(owner.id, candidate(), command_id=uuid4())
    theirs = await sources.subscribe_source(stranger.id, candidate(), command_id=uuid4())
    repo = NewsRepository(db_session)
    a, b, c = await _collect(repo, mine.source_id, ("a", "A"), ("b", "B"), ("c", "C"), at=NOW)
    foreign = await _collect(repo, theirs.source_id, ("a", "A"), at=NOW)
    reading = NewsReading(db_session)
    await reading.set_state(owner.id, b, NewsReadPatch(read=True), expected_version=0)
    await reading.set_state(owner.id, c, NewsReadPatch(read=True), expected_version=0)
    # C is corrected after it was read; D arrives after the command is given.
    (corrected,) = await _collect(repo, mine.source_id, ("c", "C, corrected"), at=NOW)
    assert corrected.article_id == c.article_id and corrected.revision_id != c.revision_id
    (late,) = await _collect(repo, mine.source_id, ("d", "D"), at=NOW + timedelta(hours=2))

    marked = await reading.mark_all_read(owner.id, now=NOW + timedelta(hours=1))

    assert marked == 2
    state_a = await reading.read_state(owner.id, a)
    assert state_a is not None and state_a.read_revision_id == a.revision_id
    assert state_a.version == 1
    state_b = await reading.read_state(owner.id, b)
    assert state_b is not None and state_b.version == 1, "read where it stands: left alone"
    state_c = await reading.read_state(owner.id, corrected)
    assert state_c is not None and state_c.read_revision_id == corrected.revision_id
    assert state_c.version == 2, "a reader holding the former version is refused"
    assert await reading.read_state(owner.id, late) is None, "arrived after the command"
    assert await reading.read_state(stranger.id, foreign[0]) is None
    # Twice is once: nothing changes, no version moves.
    assert await reading.mark_all_read(owner.id, now=NOW + timedelta(hours=1)) == 0
    again = await reading.read_state(owner.id, corrected)
    assert again is not None and again.version == 2
