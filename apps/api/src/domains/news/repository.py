"""Transactional collection and owner-scoped reading of immutable News revisions."""

import hashlib
from datetime import datetime, timedelta
from itertools import batched
from uuid import UUID, uuid4

from sqlalchemy import Select, or_, select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import NEWS_DB_BATCH_ROWS
from src.core.repository import BaseRepository
from src.core.security.authorization import check_resource_ownership_by_user_id
from src.domains.news.content import item_content, open_content, seal_content
from src.domains.news.contracts import (
    IngestionReceipt,
    NewsArticleRef,
    NewsContentKind,
    NewsSourceState,
    SourceClaim,
)
from src.domains.news.errors import NewsError, refuse
from src.domains.news.events import arm_source_changed
from src.domains.news.models import NewsArticle, NewsArticleRevision, NewsSource, NewsSubscription
from src.domains.news.retention import live_article_for, source_retention_days
from src.domains.news.schemas import NewsStoredContent
from src.domains.news.sources.models import ParsedFeed, ParsedItem
from src.domains.news.sources.normalization import article_destination
from src.domains.users.active_reader import require_active_owner_read


def _archived(entries: list[tuple[str, ParsedItem]], cutoff: datetime) -> frozenset[str]:
    """The identities whose source dates them before ``cutoff``: an undated item is never one."""
    return frozenset(
        key for key, item in entries if item.published_at is not None and item.published_at < cutoff
    )


class NewsRepository(BaseRepository[NewsArticle]):
    """Network work happens between committed claim and conditioned settlement, never here."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, NewsArticle)

    async def claim_source(self, source_id: UUID, *, now: datetime) -> SourceClaim | None:
        """Claim an idle source atomically; the caller commits before any external wait."""
        await self._fence_owner(source_id)
        token = uuid4()
        row = (
            await self.db.execute(
                update(NewsSource)
                .where(NewsSource.id == source_id, NewsSource.claim_token.is_(None))
                .values(claim_token=token, claimed_at=now, claim_fence=NewsSource.claim_fence + 1)
                .returning(NewsSource.generation, NewsSource.claim_fence)
            )
        ).one_or_none()
        return SourceClaim(source_id, row[0], token, row[1]) if row is not None else None

    async def apply_article_batch(
        self,
        claim: SourceClaim,
        batch: ParsedFeed,
        *,
        fetched_at: datetime,
        etag: str | None = None,
        last_modified: str | None = None,
    ) -> IngestionReceipt:
        """Publish revisions and validators together only under the current collection fence."""
        if not batch.valid or fetched_at.tzinfo is None:
            raise ValueError("An accepted source and aware observation instant are required")
        # Account deletion locks its user before deleting sources: keep that order here too.
        await self._fence_owner(claim.source_id)
        # The subscribers' longest horizon is read with the fenced row: no read of its own.
        fenced = (
            await self.db.execute(
                select(NewsSource, source_retention_days(source_id=claim.source_id))
                .where(
                    NewsSource.id == claim.source_id,
                    NewsSource.generation == claim.generation,
                    NewsSource.claim_token == claim.token,
                    NewsSource.claim_fence == claim.fence,
                )
                .with_for_update(of=NewsSource)
                .execution_options(populate_existing=True)
            )
        ).one_or_none()
        if fenced is None:
            return IngestionReceipt(False)
        source, horizon = fenced
        receipt = await self._ingest_batch(source.id, batch.items, fetched_at, horizon=horizon)
        source.etag = etag
        source.last_modified = last_modified
        source.last_success_at = fetched_at
        source.state = (
            NewsSourceState.EXPIRED
            if batch.expired
            else NewsSourceState.HEALTHY if batch.items else NewsSourceState.EMPTY
        )
        if batch.kind is not None:
            source.kind = batch.kind
        source.failures = 0
        source.claim_token = None
        source.claimed_at = None
        await self.db.flush()
        await arm_source_changed(self.db, source.id)
        return receipt

    async def _fence_owner(self, source_id: UUID) -> None:
        """Follow account deletion's user-before-source lock order; catalogue reads have no owner."""
        owner = await self.db.scalar(select(NewsSource.user_id).where(NewsSource.id == source_id))
        if owner is not None:
            await require_active_owner_read(self.db, owner)

    async def _articles_for_batch(
        self,
        source_id: UUID,
        identities: set[str],
        fetched_at: datetime,
        *,
        never_create: frozenset[str] = frozenset(),
    ) -> tuple[dict[str, NewsArticle], set[UUID]]:
        """Lock existing identities in bounded groups and materialize missing ones in one flush.

        An identity in ``never_create`` that is not known yet stays unknown.
        """
        rows: list[NewsArticle] = []
        for group in batched(identities, NEWS_DB_BATCH_ROWS, strict=False):
            rows.extend(
                (
                    await self.db.scalars(
                        select(NewsArticle)
                        .where(
                            NewsArticle.source_id == source_id, NewsArticle.identity_hash.in_(group)
                        )
                        .order_by(NewsArticle.id)
                        .with_for_update()
                        .execution_options(populate_existing=True)
                    )
                ).all()
            )
        articles = {row.identity_hash: row for row in rows}
        created: set[UUID] = set()
        for identity in identities - articles.keys() - never_create:
            article = NewsArticle(
                id=uuid4(),
                source_id=source_id,
                identity_hash=identity,
                first_seen_at=fetched_at,
                last_seen_at=fetched_at,
                current_revision_id=None,
                expired_at=None,
            )
            self.db.add(article)
            articles[identity] = article
            created.add(article.id)
        for article in articles.values():
            article.last_seen_at = max(article.last_seen_at, fetched_at)
        await self.db.flush()
        return articles, created

    async def _ingest_batch(
        self,
        source_id: UUID,
        items: tuple[ParsedItem, ...],
        fetched_at: datetime,
        *,
        horizon: int,
    ) -> IngestionReceipt:
        """Advance observation for every identity and publish only nonexpired revisions.

        An item the source still lists, published before the longest horizon of its
        subscribers, is no news for any of them: it is not created, so a feed's archive is
        never shown, translated nor judged (ADR-402 amendment (n); production, 2026-12-03:
        one feed brought 1,442 items back to 2015). One already known keeps being observed,
        and an item whose source gives no date is created as before.

        Args:
            source_id: The fenced source.
            items: What its read brought.
            fetched_at: The read's instant.
            horizon: The longest retention of the source's subscribers, in days.
        """
        if not items:
            return IngestionReceipt(True)
        entries = [(hashlib.sha256(item.identity.encode()).hexdigest(), item) for item in items]
        articles, created = await self._articles_for_batch(
            source_id,
            {key for key, _ in entries},
            fetched_at,
            never_create=_archived(entries, fetched_at - timedelta(days=horizon)),
        )
        eligible = [
            (articles[key], item)
            for key, item in entries
            if key in articles and articles[key].expired_at is None
        ]
        before = {article.id: article.current_revision_id for article, _ in eligible}
        references = await self._write_revisions(eligible, fetched_at)
        changed = sum(
            1
            for ref in references
            if ref.article_id not in created and before[ref.article_id] != ref.revision_id
        )
        return IngestionReceipt(True, len(created), changed, references)

    async def _write_revisions(
        self, entries: list[tuple[NewsArticle, ParsedItem]], fetched_at: datetime
    ) -> tuple[NewsArticleRef, ...]:
        """Reuse immutable revisions by hash and return one final head per article in source order."""
        pairs = {(article.id, item.content_hash) for article, item in entries}
        rows: list[NewsArticleRevision] = []
        for group in batched(pairs, NEWS_DB_BATCH_ROWS, strict=False):
            rows.extend(
                (
                    await self.db.scalars(
                        select(NewsArticleRevision).where(
                            tuple_(
                                NewsArticleRevision.article_id, NewsArticleRevision.content_hash
                            ).in_(group)
                        )
                    )
                ).all()
            )
        revisions = {(row.article_id, row.content_hash): row for row in rows}
        heads: dict[UUID, NewsArticleRef] = {}
        for article, item in entries:
            key = article.id, item.content_hash
            revision = revisions.get(key)
            if revision is None:
                revision = NewsArticleRevision(
                    id=uuid4(),
                    article_id=article.id,
                    content_hash=item.content_hash,
                    content_encrypted=seal_content(item_content(item)),
                    has_image=bool(item.images),
                    has_source=article_destination(item.url) is not None,
                    source_language=item.language,
                    content_kind=NewsContentKind(item.content_kind),
                    published_at=item.published_at,
                    modified_at=item.modified_at,
                    fetched_at=fetched_at,
                )
                self.db.add(revision)
                revisions[key] = revision
            article.current_revision_id = revision.id
            heads[article.id] = NewsArticleRef(article.id, revision.id)
        await self.db.flush()
        return tuple(heads.values())

    def _owned_revisions(self, owner: UUID) -> Select[tuple[NewsSubscription, str]]:
        """One ownership predicate for words, state, copies and retained assistant references."""
        return (
            select(NewsSubscription, NewsArticleRevision.content_encrypted)
            .join(NewsArticle, NewsArticle.source_id == NewsSubscription.source_id)
            .join(NewsSource, NewsSource.id == NewsArticle.source_id)
            .join(NewsArticleRevision, NewsArticleRevision.article_id == NewsArticle.id)
            .where(
                NewsSubscription.user_id == owner,
                live_article_for(owner),
                or_(NewsSource.user_id.is_(None), NewsSource.user_id == owner),
            )
        )

    def _reference_query(
        self, owner: UUID, reference: NewsArticleRef
    ) -> Select[tuple[NewsSubscription, str]]:
        """Bind the owned selection to the exact immutable revision requested."""
        return self._owned_revisions(owner).where(
            NewsArticle.id == reference.article_id,
            NewsArticleRevision.id == reference.revision_id,
        )

    async def current_owned_refs(
        self, owner: UUID, references: set[tuple[UUID, UUID]]
    ) -> set[tuple[UUID, UUID]]:
        """Validate a bounded context in one query, without decrypting or loading article words."""
        if not references:
            return set()
        rows = await self.db.execute(
            self._owned_revisions(owner)
            .with_only_columns(NewsArticle.id, NewsArticleRevision.id)
            .where(
                NewsArticle.current_revision_id == NewsArticleRevision.id,
                tuple_(NewsArticle.id, NewsArticleRevision.id).in_(references),
            )
        )
        return {(row[0], row[1]) for row in rows}

    async def authorize_article(
        self, owner: UUID, reference: NewsArticleRef, *, lock_content: bool = False
    ) -> None:
        """Authorize a reading choice without selecting or decrypting publisher words."""
        await require_active_owner_read(self.db, owner)
        query = self._reference_query(owner, reference).with_only_columns(NewsSubscription)
        if lock_content:
            query = query.with_for_update(read=True, of=NewsArticle)
        row = await self.db.scalar(query)
        check_resource_ownership_by_user_id(row, owner, "news_article", hide_existence=True)

    async def read_article(
        self, owner: UUID, reference: NewsArticleRef, *, lock_content: bool = False
    ) -> NewsStoredContent:
        """Authorize through an existing subscription and the revision's own parent."""
        await require_active_owner_read(self.db, owner)
        query = self._reference_query(owner, reference)
        if lock_content:
            query = query.with_for_update(read=True, of=NewsArticle)
        result = (await self.db.execute(query)).one_or_none()
        check_resource_ownership_by_user_id(
            result[0] if result is not None else None, owner, "news_article", hide_existence=True
        )
        if result is None:
            refuse(NewsError.NOT_FOUND, 404)
        return open_content(result[1])
