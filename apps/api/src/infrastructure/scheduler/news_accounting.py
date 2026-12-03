"""Compose News receipts with native usage recovery; this module has no provider door."""

from uuid import UUID

import structlog
from sqlalchemy import or_, select

from src.core.constants import NEWS_DB_BATCH_ROWS
from src.domains.chat.batch_models import UsagePersistenceBatch
from src.domains.news.call_receipts import NewsCallReceipts
from src.domains.news.job_models import NewsJobCall
from src.domains.news.job_state import NewsCallState
from src.infrastructure.database.session import get_db_context
from src.infrastructure.scheduler.usage_batch_recovery import recover_usage_batch

logger = structlog.get_logger(__name__)


async def reconcile_news_call(identity: UUID) -> bool:
    """Receive, apply and reconcile are independently restartable, even after account deletion."""
    async with get_db_context() as db:
        batch_id = await db.scalar(
            select(NewsJobCall.native_batch_id).where(NewsJobCall.id == identity)
        )
    if batch_id is None:
        return False
    if not await recover_usage_batch(batch_id):
        return False
    async with get_db_context() as db:
        return await NewsCallReceipts(db).reconcile(identity, batch_id)


async def reconcile_received_news() -> None:
    """A bounded maintenance pass remains enabled when collection and AI are switched off."""
    async with get_db_context() as db:
        identities = tuple(
            (
                await db.scalars(
                    select(NewsJobCall.id)
                    .join(
                        UsagePersistenceBatch,
                        UsagePersistenceBatch.id == NewsJobCall.native_batch_id,
                    )
                    .where(
                        NewsJobCall.state == NewsCallState.RECEIVED,
                        or_(NewsJobCall.usage_complete, UsagePersistenceBatch.applied_at.is_(None)),
                    )
                    .order_by(NewsJobCall.received_at, NewsJobCall.id)
                    .limit(NEWS_DB_BATCH_ROWS)
                )
            ).all()
        )
    for identity in identities:
        try:
            await reconcile_news_call(identity)
        except Exception:
            logger.exception("news_receipt_recovery_failed", call_id=str(identity))
