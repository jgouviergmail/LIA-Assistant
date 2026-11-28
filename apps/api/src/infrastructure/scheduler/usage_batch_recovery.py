"""Bounded recovery of received usage envelopes, never of provider execution."""

from uuid import UUID

import structlog
from sqlalchemy import select

from src.core.constants import USAGE_BATCH_RECOVERY_LIMIT
from src.domains.chat.batch_models import UsagePersistenceBatch
from src.domains.chat.batch_repository import UsageBatchRepository
from src.domains.chat.service import TrackingContext
from src.domains.conversations.models import Conversation
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)


async def recover_received_usage() -> None:
    """One row-locked native ingester wins; concurrent closers observe its receipt."""
    async with get_db_context() as db:
        identities = list(
            (
                await db.scalars(
                    select(UsagePersistenceBatch.id)
                    .where(UsagePersistenceBatch.applied_at.is_(None))
                    .order_by(UsagePersistenceBatch.created_at, UsagePersistenceBatch.id)
                    .limit(USAGE_BATCH_RECOVERY_LIMIT)
                )
            ).all()
        )
    for identity in identities:
        try:
            await recover_usage_batch(identity)
        except Exception:
            logger.exception("usage_batch_recovery_failed", batch_id=str(identity))


async def recover_usage_batch(identity: UUID) -> bool:
    """Recover a durable usage envelope through the same native ingestion transaction."""
    async with get_db_context() as db:
        batch = await UsageBatchRepository(db).received(identity)
        if batch is None:
            return False
        conversation = None
        if batch.conversation_id is not None:
            conversation = await db.scalar(
                select(Conversation.id).where(
                    Conversation.id == batch.conversation_id, Conversation.user_id == batch.user_id
                )
            )
    tracker = TrackingContext(
        batch.run_id,
        batch.user_id,
        batch.session_id,
        conversation,
        auto_commit=False,
        publish_run_records=False,
    )
    tracker._pending_batch = batch
    tracker._node_records.extend(batch.nodes)
    tracker._google_api_records.extend(batch.google)
    tracker._image_generation_records.extend(batch.images)
    tracker._tts_records.extend(batch.tts)
    tracker._message_count = batch.messages
    await tracker.commit(strict=True)
    return True
