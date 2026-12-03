"""Private source subscription commands, with owner serialization and replay receipts."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import NEWS_COMMAND_RETENTION_DAYS
from src.core.repository import BaseRepository
from src.core.security.authorization import check_resource_ownership_by_user_id
from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.news.contracts import NewsSourceKind
from src.domains.news.errors import NewsError, refuse
from src.domains.news.events import arm_news_changed
from src.domains.news.models import (
    NewsArticle,
    NewsArticleState,
    NewsPreferences,
    NewsSource,
    NewsSourceCommand,
    NewsSubscription,
)
from src.domains.news.ownership import lock_news_owner
from src.domains.news.schemas import NewsSubscriptionPatch
from src.domains.news.sources.discovery import DiscoveryCandidate
from src.domains.news.sources.normalization import canonical_url, content_digest


def _candidate_address(discovery: DiscoveryCandidate) -> tuple[str, NewsSourceKind]:
    """Accept only the canonical address and format of a validated discovery result."""
    address = canonical_url(discovery.url, discovery.url)
    if address is None or not discovery.feed.valid or discovery.feed.kind is None:
        refuse(NewsError.SOURCE_INVALID, 422)
    return address, NewsSourceKind(discovery.feed.kind)


class NewsSourcesRepository(BaseRepository[NewsSubscription]):
    """The bounded per-owner source list is compared after decryption, never by ciphertext."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, NewsSubscription)

    async def private_source(self, owner: UUID, url: str) -> NewsSource | None:
        """Find an exact normalized address in this account's private bounded list."""
        rows = (await self.db.scalars(select(NewsSource).where(NewsSource.user_id == owner))).all()
        for row in rows:
            if row.url_encrypted is not None and decrypt_data(row.url_encrypted) == url:
                return row
        return None

    async def subscription(self, owner: UUID, identity: UUID) -> NewsSubscription:
        """Authorize privately, with no administrator bypass and no identity-map stale state."""
        row = await self.db.scalar(
            select(NewsSubscription)
            .where(NewsSubscription.id == identity, NewsSubscription.user_id == owner)
            .execution_options(populate_existing=True)
        )
        check_resource_ownership_by_user_id(row, owner, "news_subscription", hide_existence=True)
        if row is None:
            refuse(NewsError.NOT_FOUND, 404)
        return row


class NewsSourcesService:
    """The candidate is server-owned discovery evidence; the public route accepts its receipt ID."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = NewsSourcesRepository(db)

    async def _replay(
        self, owner: UUID, command_id: UUID, fingerprint: str
    ) -> NewsSubscription | None:
        """Resolve one command's original subscription without accepting a different payload."""
        receipt = await self.db.scalar(
            select(NewsSourceCommand).where(
                NewsSourceCommand.user_id == owner, NewsSourceCommand.command_id == command_id
            )
        )
        if receipt is None:
            return None
        if receipt.fingerprint != fingerprint:
            refuse(NewsError.CONFLICT, 409)
        if receipt.subscription_id is None or receipt.expires_at <= datetime.now(UTC):
            refuse(NewsError.NOT_FOUND, 410)
        return await self.repository.subscription(owner, receipt.subscription_id)

    async def subscribe_source(
        self,
        owner: UUID,
        discovery: DiscoveryCandidate,
        *,
        command_id: UUID,
        verified_until: datetime | None = None,
    ) -> NewsSubscription:
        """Join an existing address or create one; persist command identity even on a join."""
        address, kind = _candidate_address(discovery)
        fingerprint = content_digest({"url": address, "kind": kind})
        await lock_news_owner(self.db, owner)
        previous = await self._replay(owner, command_id, fingerprint)
        if previous is not None:
            return previous
        if verified_until is not None and verified_until <= datetime.now(UTC):
            refuse(NewsError.SOURCE_INVALID, 409)
        source = await self.repository.private_source(owner, address)
        subscription = await self._subscribe(owner, source, address, kind)
        self.db.add(
            NewsSourceCommand(
                user_id=owner,
                command_id=command_id,
                fingerprint=fingerprint,
                subscription_id=subscription.id,
                expires_at=datetime.now(UTC) + timedelta(days=NEWS_COMMAND_RETENTION_DAYS),
            )
        )
        # A source just chosen is read at the next pass: the person asked for it, and what
        # they ask for never waits for their account's sweep period.
        await self.db.execute(
            update(NewsPreferences)
            .where(NewsPreferences.user_id == owner)
            .values(last_sweep_at=None)
        )
        await self.db.flush()
        arm_news_changed(self.db, owner)
        return subscription

    async def _subscribe(
        self, owner: UUID, source: NewsSource | None, address: str, kind: NewsSourceKind
    ) -> NewsSubscription:
        """Join before asking the source cap; a refused new selection creates no orphan."""
        if source is not None:
            existing = await self.db.scalar(
                select(NewsSubscription).where(
                    NewsSubscription.user_id == owner, NewsSubscription.source_id == source.id
                )
            )
            if existing is not None:
                return existing
        count = await self.db.scalar(
            select(func.count())
            .select_from(NewsSubscription)
            .where(NewsSubscription.user_id == owner)
        )
        if (count or 0) >= settings.news_sources_max:
            refuse(NewsError.SOURCES_LIMIT, 409)
        if source is None:
            source = NewsSource(user_id=owner, url_encrypted=encrypt_data(address), kind=kind)
            self.db.add(source)
            await self.db.flush()
        subscription = NewsSubscription(user_id=owner, source_id=source.id)
        self.db.add(subscription)
        await self.db.flush()
        return subscription

    async def unsubscribe(self, owner: UUID, identity: UUID, *, expected_version: int) -> None:
        """Remove selection and its private source; an independent saved copy survives."""
        await lock_news_owner(self.db, owner)
        row = await self.repository.subscription(owner, identity)
        if row.version != expected_version:
            refuse(NewsError.CONFLICT, 409)
        source_id = row.source_id
        await self.db.delete(row)
        await self.db.flush()
        await self._discard_selection(owner, source_id)
        arm_news_changed(self.db, owner)

    async def _discard_selection(self, owner: UUID, source_id: UUID) -> None:
        """Remove this person's derived selection state; a catalogue source remains shared."""
        article_ids = select(NewsArticle.id).where(NewsArticle.source_id == source_id)
        await self.db.execute(
            delete(NewsArticleState).where(
                NewsArticleState.user_id == owner, NewsArticleState.article_id.in_(article_ids)
            )
        )
        await self.db.execute(
            update(NewsSource)
            .where(NewsSource.id == source_id, NewsSource.manual_requested_by == owner)
            .values(manual_requested_by=None, manual_requested_at=None)
        )
        await self.db.execute(
            delete(NewsSource).where(NewsSource.id == source_id, NewsSource.user_id == owner)
        )
        await self.db.flush()

    async def update_subscription(
        self, owner: UUID, identity: UUID, patch: NewsSubscriptionPatch, *, expected_version: int
    ) -> NewsSubscription:
        """CAS edit; pausing a private source revokes collection that already left for the network."""
        await lock_news_owner(self.db, owner)
        row = await self.repository.subscription(owner, identity)
        if row.version != expected_version:
            refuse(NewsError.CONFLICT, 409)
        if "paused" in patch.model_fields_set and row.paused != patch.paused:
            await self.db.execute(
                update(NewsSource)
                .where(NewsSource.id == row.source_id, NewsSource.user_id == owner)
                .values(generation=NewsSource.generation + 1, claim_token=None, claimed_at=None)
            )
        for field in patch.model_fields_set - {"label"}:
            setattr(row, field, getattr(patch, field))
        if "label" in patch.model_fields_set:
            row.label_encrypted = encrypt_data(patch.label) if patch.label is not None else None
        row.version += 1
        await self.db.flush()
        arm_news_changed(self.db, owner)
        return row

    async def replace_source(
        self, owner: UUID, identity: UUID, discovery: DiscoveryCandidate, *, expected_version: int
    ) -> NewsSubscription:
        """A different address is a new technical identity; old GUIDs cannot collide with it."""
        address, kind = _candidate_address(discovery)
        await lock_news_owner(self.db, owner)
        row = await self.repository.subscription(owner, identity)
        if row.version != expected_version:
            refuse(NewsError.CONFLICT, 409)
        source = await self.repository.private_source(owner, address)
        if source is not None and source.id != row.source_id:
            refuse(NewsError.CONFLICT, 409)
        if source is None:
            source = NewsSource(user_id=owner, url_encrypted=encrypt_data(address), kind=kind)
            self.db.add(source)
            await self.db.flush()
        old_source = row.source_id
        row.source_id = source.id
        row.version += 1
        await self.db.flush()
        if old_source != source.id:
            await self._discard_selection(owner, old_source)
        await self.db.flush()
        arm_news_changed(self.db, owner)
        return row
