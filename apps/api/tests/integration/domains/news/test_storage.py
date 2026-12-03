"""News ownership, immutable corrections and source receipts on real PostgreSQL."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.engine import Connection, ExecutionContext
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import BaseAPIException
from src.core.security.utils import decrypt_data
from src.domains.news.contracts import NewsArticleRef
from src.domains.news.library import NewsLibrary
from src.domains.news.models import NewsArticle, NewsArticleRevision, NewsSource
from src.domains.news.repository import NewsRepository
from src.domains.news.sources.discovery import DiscoveryCandidate
from src.domains.news.sources.parsing import parse_public_feed
from src.domains.news.sources_service import NewsSourcesService
from src.domains.users.models import User
from tests.fixtures.factories import UserFactory

pytestmark = pytest.mark.integration
NOW = datetime(2026, 12, 1, 10, tzinfo=UTC)


def candidate(*, title: str = "First report", path: str = "/feed") -> DiscoveryCandidate:
    body = (
        '<rss version="2.0"><channel><title>Science</title><link>https://example.org</link>'
        f"<item><guid>stable-one</guid><title>{title}</title><description>Evidence.</description>"
        "</item></channel></rss>"
    ).encode()
    url = f"https://example.org{path}"
    return DiscoveryCandidate(url, parse_public_feed(body, source_url=url, fetched_at=NOW))


async def person(db: AsyncSession) -> User:
    user = UserFactory.create()
    db.add(user)
    await db.flush()
    return user


async def test_subscribing_twice_reuses_private_identity_without_ciphertext_uniqueness(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    service = NewsSourcesService(db_session)
    first = await service.subscribe_source(owner.id, candidate(), command_id=uuid4())
    again = await service.subscribe_source(owner.id, candidate(), command_id=uuid4())
    assert first.id == again.id
    source = await db_session.get(NewsSource, first.source_id)
    assert source is not None and source.user_id == owner.id
    assert source.public_url is None and source.url_encrypted is not None
    assert source.url_encrypted != candidate().url
    assert decrypt_data(source.url_encrypted) == candidate().url
    stranger = await person(db_session)
    other = await service.subscribe_source(stranger.id, candidate(), command_id=uuid4())
    assert other.source_id != first.source_id


async def test_a_reused_command_cannot_change_its_source(db_session: AsyncSession) -> None:
    owner = await person(db_session)
    service = NewsSourcesService(db_session)
    command = uuid4()
    first = await service.subscribe_source(owner.id, candidate(), command_id=command)
    assert (
        await service.subscribe_source(owner.id, candidate(), command_id=command)
    ).id == first.id
    with pytest.raises(BaseAPIException) as refusal:
        await service.subscribe_source(owner.id, candidate(path="/other"), command_id=command)
    assert refusal.value.status_code == 409


async def test_a_command_joining_an_existing_subscription_still_binds_its_payload(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    service = NewsSourcesService(db_session)
    await service.subscribe_source(owner.id, candidate(), command_id=uuid4())
    alias = uuid4()
    await service.subscribe_source(owner.id, candidate(), command_id=alias)
    with pytest.raises(BaseAPIException) as refusal:
        await service.subscribe_source(owner.id, candidate(path="/other"), command_id=alias)
    assert refusal.value.status_code == 409


async def test_correction_adds_revision_and_failed_transaction_keeps_validators(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    subscribed = await NewsSourcesService(db_session).subscribe_source(
        owner.id, candidate(), command_id=uuid4()
    )
    repo = NewsRepository(db_session)
    claim = await repo.claim_source(subscribed.source_id, now=NOW)
    assert claim is not None
    original = await repo.apply_article_batch(claim, candidate().feed, fetched_at=NOW, etag='"v1"')
    assert original.accepted and original.created == 1 and original.changed == 0
    first_revision = original.revisions[0]
    claim = await repo.claim_source(subscribed.source_id, now=NOW + timedelta(minutes=1))
    assert claim is not None
    corrected = await repo.apply_article_batch(
        claim, candidate(title="Correction").feed, fetched_at=NOW, etag='"v2"'
    )
    assert corrected.created == 0 and corrected.changed == 1
    assert corrected.revisions[0].article_id == first_revision.article_id
    assert corrected.revisions[0].revision_id != first_revision.revision_id
    old = await repo.read_article(owner.id, first_revision)
    assert old.title == "First report" and old.published_at is None
    assert await db_session.scalar(select(func.count()).select_from(NewsArticleRevision)) == 2
    source = await db_session.get(NewsSource, subscribed.source_id)
    assert source is not None and source.etag == '"v2"'

    with pytest.raises(RuntimeError, match="rollback test"):
        async with db_session.begin_nested():
            next_claim = await repo.claim_source(subscribed.source_id, now=NOW)
            assert next_claim is not None
            await repo.apply_article_batch(
                next_claim, candidate(title="Rolled back").feed, fetched_at=NOW, etag='"v3"'
            )
            raise RuntimeError("rollback test")
    await db_session.refresh(source)
    assert source.etag == '"v2"'
    assert await db_session.scalar(select(func.count()).select_from(NewsArticleRevision)) == 2


async def test_stale_claim_and_foreign_reader_cannot_publish_or_read(
    db_session: AsyncSession,
) -> None:
    owner, stranger = await person(db_session), await person(db_session)
    service = NewsSourcesService(db_session)
    subscribed = await service.subscribe_source(owner.id, candidate(), command_id=uuid4())
    repo = NewsRepository(db_session)
    claim = await repo.claim_source(subscribed.source_id, now=NOW)
    assert claim is not None
    ingested = await repo.apply_article_batch(claim, candidate().feed, fetched_at=NOW)
    replay = await repo.apply_article_batch(claim, candidate(title="Stale").feed, fetched_at=NOW)
    assert not replay.accepted
    with pytest.raises(BaseAPIException) as refusal:
        await repo.read_article(stranger.id, ingested.revisions[0])
    assert refusal.value.status_code == 404


async def test_saved_copy_survives_unsubscribe_and_cannot_cross_accounts(
    db_session: AsyncSession,
) -> None:
    owner, stranger = await person(db_session), await person(db_session)
    service = NewsSourcesService(db_session)
    subscribed = await service.subscribe_source(owner.id, candidate(), command_id=uuid4())
    repo = NewsRepository(db_session)
    claim = await repo.claim_source(subscribed.source_id, now=NOW)
    assert claim is not None
    ingested = await repo.apply_article_batch(claim, candidate().feed, fetched_at=NOW)
    library = NewsLibrary(db_session)
    saved = await library.save_article(owner.id, ingested.revisions[0])
    assert (await library.save_article(owner.id, ingested.revisions[0])).id == saved.id
    await service.unsubscribe(owner.id, subscribed.id, expected_version=subscribed.version)
    assert await db_session.get(NewsArticle, ingested.revisions[0].article_id) is None
    assert (await library.read_saved(owner.id, saved.id)).title == "First report"
    with pytest.raises(BaseAPIException) as refusal:
        await library.read_saved(stranger.id, saved.id)
    assert refusal.value.status_code == 404
    with pytest.raises(BaseAPIException):
        await repo.read_article(owner.id, NewsArticleRef(uuid4(), uuid4()))
    await library.delete_saved(owner.id, saved.id)
    with pytest.raises(BaseAPIException) as deleted:
        await library.read_saved(owner.id, saved.id)
    assert deleted.value.status_code == 404


async def test_batch_collection_has_no_per_article_read_round_trips(
    db_session: AsyncSession,
) -> None:
    owner = await person(db_session)
    source = await NewsSourcesService(db_session).subscribe_source(
        owner.id, candidate(), command_id=uuid4()
    )
    repo = NewsRepository(db_session)
    claim = await repo.claim_source(source.source_id, now=NOW)
    assert claim is not None
    entries = "".join(f"<item><guid>{i}</guid><title>Report {i}</title></item>" for i in range(40))
    feed = parse_public_feed(
        f"<rss><channel><title>Reports</title>{entries}</channel></rss>".encode(),
        source_url=candidate().url,
        fetched_at=NOW,
    )
    reads: list[str] = []

    def observe(
        connection: Connection,
        cursor: object,
        statement: str,
        parameters: object,
        context: ExecutionContext | None,
        executemany: bool,
    ) -> None:
        if statement.lstrip().startswith("SELECT"):
            reads.append(statement.split()[0])

    connection = (await db_session.connection()).sync_connection
    event.listen(connection, "before_cursor_execute", observe)
    try:
        result = await repo.apply_article_batch(claim, feed, fetched_at=NOW)
    finally:
        event.remove(connection, "before_cursor_execute", observe)
    assert result.created == 40
    assert len(reads) <= 6, f"Collection performed {len(reads)} reads for 40 articles"
