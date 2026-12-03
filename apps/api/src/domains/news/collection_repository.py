"""Short SQL claims for public-source reading; no connection survives a fetch."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Select, case, func, literal, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from src.core.config import settings
from src.core.constants import NEWS_COLLECTION_BACKOFF_BASE_SECONDS
from src.core.repository import BaseRepository
from src.core.security.utils import decrypt_data
from src.domains.news.access import news_enabled
from src.domains.news.contracts import NewsSourceKind, NewsSourceState, SourceClaim
from src.domains.news.events import arm_source_changed
from src.domains.news.models import NewsArticle, NewsPreferences, NewsSource, NewsSubscription
from src.domains.news.ownership import lock_news_owner
from src.domains.news.repository import NewsRepository
from src.domains.news.sources.models import ParsedFeed
from src.domains.users.models import User
from src.infrastructure.utils.retry_after import retry_after_seconds
from src.infrastructure.web_content.fetch import FetchOutcome, FetchResult


@dataclass(frozen=True, slots=True)
class NewsCollectionWork:
    """Detached authority and request validators; encrypted address opens only for the reader."""

    claim: SourceClaim
    url: str
    kind: NewsSourceKind
    etag: str | None
    last_modified: str | None
    manual_requested_at: datetime | None = None


def _due_sources(
    now: datetime, automatic_owners: tuple[UUID, ...] | None = None
) -> Select[tuple[UUID]]:
    """Fastest active subscriber determines cadence of a public source, private ones stay private."""
    frequency = func.coalesce(NewsSubscription.frequency_minutes, NewsPreferences.frequency_minutes)
    automatic = (
        NewsPreferences.enabled.is_(True)
        & NewsSubscription.paused.is_(False)
        & frequency.is_not(None)
    )
    if automatic_owners is not None:
        automatic &= NewsSubscription.user_id.in_(automatic_owners)
    manual = (
        NewsSource.manual_requested_by == NewsSubscription.user_id
    ) & NewsSource.manual_requested_at.is_not(None)
    eligible = (
        select(
            NewsSubscription.source_id.label("source_id"),
            func.min(case((automatic, frequency), else_=None)).label("minutes"),
            func.bool_or(manual).label("manual"),
        )
        .outerjoin(NewsPreferences, NewsPreferences.user_id == NewsSubscription.user_id)
        .join(User, User.id == NewsSubscription.user_id)
        .join(NewsSource, NewsSource.id == NewsSubscription.source_id)
        .where(
            automatic | manual,
            User.is_active.is_(True),
            User.deleted_at.is_(None),
            or_(NewsSource.user_id.is_(None), NewsSource.user_id == NewsSubscription.user_id),
        )
        .group_by(NewsSubscription.source_id)
        .subquery()
    )
    return (
        select(NewsSource.id)
        .join(eligible, eligible.c.source_id == NewsSource.id)
        .where(
            (NewsSource.state != NewsSourceState.EXPIRED) | eligible.c.manual,
            or_(NewsSource.next_attempt_at.is_(None), NewsSource.next_attempt_at <= now),
            or_(
                eligible.c.manual,
                NewsSource.last_success_at.is_(None),
                NewsSource.last_success_at
                <= literal(now, type_=DateTime(timezone=True))
                - eligible.c.minutes * timedelta(minutes=1),
            ),
            or_(
                NewsSource.claim_token.is_(None),
                NewsSource.claimed_at
                <= now
                - timedelta(
                    seconds=settings.news_collection_timeout_seconds + settings.news_claim_seconds
                ),
            ),
        )
        .order_by(NewsSource.last_success_at.asc().nullsfirst(), NewsSource.id)
    )


class NewsCollectionRepository(BaseRepository[NewsSource]):
    """HTTP reads may be safely reclaimed; their old writers still lose the token/fence check."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, NewsSource)

    async def claim_next(
        self,
        *,
        now: datetime,
        attempted: frozenset[UUID] = frozenset(),
        automatic_owners: tuple[UUID, ...] | None = None,
    ) -> NewsCollectionWork | None:
        """Claim one due source, committing before a caller constructs its HTTP client."""
        if not await news_enabled(self.db):
            return None
        if now.tzinfo is None:
            raise ValueError("news_aware_instant_required")
        candidates = tuple(
            (
                await self.db.scalars(
                    _due_sources(now, automatic_owners)
                    .where(NewsSource.id.not_in(attempted))
                    .limit(settings.news_collection_batch)
                )
            ).all()
        )
        for identity in candidates:
            work = await self._claim_one(identity, now=now, automatic_owners=automatic_owners)
            if work is not None:
                return work
        return None

    async def _claim_one(
        self, identity: UUID, *, now: datetime, automatic_owners: tuple[UUID, ...] | None
    ) -> NewsCollectionWork | None:
        owner = await self.db.scalar(select(NewsSource.user_id).where(NewsSource.id == identity))
        if owner is not None:
            await lock_news_owner(self.db, owner)
        row = await self.db.scalar(
            select(NewsSource)
            .where(
                NewsSource.id == identity, NewsSource.id.in_(_due_sources(now, automatic_owners))
            )
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        )
        if row is None:
            return None
        row.claim_token, row.claimed_at = uuid4(), now
        row.last_attempt_at = now
        row.claim_fence += 1
        await self.db.flush()
        address = row.public_url if row.user_id is None else decrypt_data(row.url_encrypted or "")
        if address is None:
            raise ValueError("news_source_address_missing")
        return NewsCollectionWork(
            SourceClaim(row.id, row.generation, row.claim_token, row.claim_fence),
            address,
            row.kind,
            row.etag,
            row.last_modified,
            row.manual_requested_at,
        )

    async def finish(
        self,
        work: NewsCollectionWork,
        result: FetchResult,
        parsed: ParsedFeed | None,
        *,
        now: datetime,
    ) -> bool:
        """Publish validators only after a valid body, or preserve them on a confirmed 304."""
        if not await news_enabled(self.db):
            return False
        owner = await self.db.scalar(
            select(NewsSource.user_id).where(NewsSource.id == work.claim.source_id)
        )
        if owner is not None:
            await lock_news_owner(self.db, owner)
        source = await self.db.scalar(
            select(NewsSource)
            .where(*self._authority(work.claim))
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if source is None:
            return False
        if source.manual_requested_at == work.manual_requested_at:
            source.manual_requested_at, source.manual_requested_by = None, None
        if result.outcome == FetchOutcome.OK and parsed is not None and parsed.valid:
            source.next_attempt_at = None
            # The repository rereads this row with populate_existing. Persist the
            # consumed manual marker first, including on runtime autoflush=False.
            await self.db.flush()
            receipt = await NewsRepository(self.db).apply_article_batch(
                work.claim,
                parsed,
                fetched_at=now,
                etag=result.etag,
                last_modified=result.last_modified,
            )
            return receipt.accepted
        if result.outcome == FetchOutcome.NOT_MODIFIED and source.last_success_at is not None:
            await self._unchanged(source, now=now)
        else:
            self._failed(source, result, parsed, now=now)
        source.claim_token, source.claimed_at = None, None
        await self.db.flush()
        await arm_source_changed(self.db, source.id)
        return True

    async def _unchanged(self, source: NewsSource, *, now: datetime) -> None:
        """Only identities present in the last successful representation were seen again."""
        await self.db.execute(
            update(NewsArticle)
            .where(
                NewsArticle.source_id == source.id,
                NewsArticle.last_seen_at == source.last_success_at,
            )
            .values(last_seen_at=now)
        )
        source.last_success_at, source.next_attempt_at, source.failures = now, None, 0
        has_articles = await self.db.scalar(
            select(NewsArticle.id)
            .where(NewsArticle.source_id == source.id, NewsArticle.last_seen_at == now)
            .limit(1)
        )
        source.state = (
            NewsSourceState.HEALTHY if has_articles is not None else NewsSourceState.EMPTY
        )

    def _failed(
        self, source: NewsSource, result: FetchResult, parsed: ParsedFeed | None, *, now: datetime
    ) -> None:
        source.failures += 1
        if result.status == 410:
            source.state = NewsSourceState.EXPIRED
        elif result.outcome == FetchOutcome.BLOCKED:
            source.state = NewsSourceState.BLOCKED
        elif result.outcome == FetchOutcome.TOO_LARGE or (parsed is not None and not parsed.valid):
            source.state = NewsSourceState.UNSUPPORTED
        else:
            source.state = NewsSourceState.DEGRADED
        ceiling = settings.news_collection_backoff_max_seconds
        exponent = min(source.failures - 1, ceiling.bit_length())
        local = min(ceiling, NEWS_COLLECTION_BACKOFF_BASE_SECONDS * (2**exponent))
        delay = max(local, retry_after_seconds(result.retry_after, now=now) or 0)
        try:
            source.next_attempt_at = now + timedelta(seconds=delay)
        except OverflowError:
            source.next_attempt_at = datetime.max.replace(tzinfo=UTC)

    @staticmethod
    def _authority(claim: SourceClaim) -> tuple[ColumnElement[bool], ...]:
        """Source identity, generation and worker token all fence writes and releases."""
        return (
            NewsSource.id == claim.source_id,
            NewsSource.generation == claim.generation,
            NewsSource.claim_token == claim.token,
            NewsSource.claim_fence == claim.fence,
        )

    async def abandon(self, claim: SourceClaim) -> None:
        """Cancellation closes only this read's claim, never a successor's authority."""
        await self.db.execute(
            update(NewsSource)
            .where(*self._authority(claim))
            .values(claim_token=None, claimed_at=None)
        )
