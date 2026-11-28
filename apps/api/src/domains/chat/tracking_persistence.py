"""Once-only ingestion of frozen native usage, including uncertain commit recovery."""

from contextlib import suppress
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import uuid4

import structlog
from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session, SessionTransaction

from src.core.config import settings
from src.core.constants import RUN_RECORDS_MAX_RUNS
from src.domains.chat.batch_repository import UsageBatchRepository
from src.domains.chat.repository import ChatRepository
from src.domains.chat.run_records import (
    _run_google_api_records,
    _run_image_generation_records,
    _run_records,
    _run_tts_records,
    evict_excess_runs,
)
from src.domains.chat.tracking_batch import UsageBatch
from src.domains.chat.tracking_records import token_log_row
from src.domains.google_api.repository import GoogleApiUsageRepository
from src.domains.usage_limits.instance_budget import InstanceBudgetService

if TYPE_CHECKING:
    from src.domains.chat.service import TrackingContext

logger = structlog.get_logger(__name__)


def freeze_usage(tracker: TrackingContext) -> UsageBatch:
    """Freeze one prefix synchronously; records arriving during SQL belong to the next batch."""
    if tracker._pending_batch is None:
        now = datetime.now(UTC)
        tracker._pending_batch = UsageBatch(
            id=uuid4(),
            user_id=tracker.user_id,
            run_id=tracker.run_id,
            session_id=tracker.session_id,
            conversation_id=tracker.conversation_id,
            received_at=now,
            nodes=tuple(
                row if row.created_at is not None else row._replace(created_at=now)
                for row in tracker._node_records
            ),
            google=tuple(tracker._google_api_records),
            images=tuple(
                row._replace(prompt_preview="") for row in tracker._image_generation_records
            ),
            tts=tuple(tracker._tts_records),
            messages=0 if tracker._message_count_committed else tracker._message_count,
        )
    return tracker._pending_batch


def acknowledge_usage(tracker: TrackingContext, batch: UsageBatch) -> None:
    """Clear only the committed prefix, after an acknowledged outer transaction commit."""
    if tracker._pending_batch is None or tracker._pending_batch.id != batch.id:
        return
    tracker._total_committed_records += len(batch.nodes)
    tracker._message_count_committed = True
    if tracker._publish_run_records:
        _run_records.setdefault(tracker.run_id, []).extend(batch.nodes)
        _run_google_api_records.setdefault(tracker.run_id, []).extend(batch.google)
        _run_image_generation_records.setdefault(tracker.run_id, []).extend(batch.images)
        _run_tts_records.setdefault(tracker.run_id, []).extend(batch.tts)
    tracker._committed_records_copy.extend(batch.nodes)
    tracker._committed_google_api_copy.extend(batch.google)
    del tracker._node_records[: len(batch.nodes)]
    del tracker._google_api_records[: len(batch.google)]
    del tracker._image_generation_records[: len(batch.images)]
    del tracker._tts_records[: len(batch.tts)]
    tracker._pending_batch = None
    for run_id in evict_excess_runs():
        logger.warning("run_records_evicted", evicted_run_id=run_id, max_runs=RUN_RECORDS_MAX_RUNS)
    logger.info(
        "token_usage_persisted",
        run_id=batch.run_id,
        batch_id=str(batch.id),
        node_count=len(batch.nodes),
    )


def _acknowledge_external(tracker: TrackingContext, batch: UsageBatch, db: AsyncSession) -> None:
    """An external transaction owns its acknowledgment; a savepoint is not its commit."""
    key = "lia_usage_batch_acknowledgments"
    registered = db.info.setdefault(key, {})
    if batch.id in registered:
        return
    token = object()
    registered[batch.id] = token
    receipt_transaction = (
        db.sync_session.get_nested_transaction() or db.sync_session.get_transaction()
    )

    def on_commit(session: Session) -> None:
        if not session.in_nested_transaction() and registered.get(batch.id) is token:
            acknowledge_usage(tracker, batch)
            registered.pop(batch.id, None)

    def on_rollback(session: Session, transaction: SessionTransaction) -> None:
        current = receipt_transaction
        while current is not None:
            if current is transaction:
                if registered.get(batch.id) is token:
                    registered.pop(batch.id, None)
                return
            current = current.parent

    # Session-scoped: callbacks vanish when this caller's session is discarded.
    # Repeated commit events are harmless because acknowledgment is identity-conditional.
    event.listen(db.sync_session, "after_commit", on_commit)
    event.listen(db.sync_session, "after_soft_rollback", on_rollback)


async def _write_ledgers(tracker: TrackingContext, db: AsyncSession, batch: UsageBatch) -> None:
    """All detailed logs, run summary, instance ledger and account statistics commit together."""
    conversation_id = await tracker._bill_conversation(db)
    repository = ChatRepository(db)
    await repository.bulk_create_token_logs(
        run_id=batch.run_id,
        user_id=batch.user_id,
        logs=[token_log_row(record) for record in batch.nodes],
    )
    google = [record for record in batch.google if not record.cached]
    if google:
        await GoogleApiUsageRepository(db).bulk_create_logs(
            [
                {
                    "user_id": batch.user_id,
                    "run_id": batch.run_id,
                    "api_name": record.api_name,
                    "endpoint": record.endpoint,
                    "cost_usd": float(record.cost_usd),
                    "cost_eur": float(record.cost_eur),
                    "usd_to_eur_rate": float(record.usd_to_eur_rate),
                    "cached": False,
                    "request_count": record.units,
                }
                for record in google
            ]
        )
    summary = batch.summary()
    await repository.create_or_update_token_summary(
        run_id=batch.run_id,
        user_id=batch.user_id,
        session_id=batch.session_id,
        conversation_id=conversation_id,
        summary_data=summary,
    )
    await InstanceBudgetService.record_run_summary(db, summary, strict=True, now=batch.received_at)
    await tracker._update_user_statistics(db, summary)


async def persist_tracker(tracker: TrackingContext, db: AsyncSession, *, commit: bool) -> None:
    """Accept once, ingest once, and keep a recoverable batch through lost acknowledgment."""
    batch = freeze_usage(tracker)
    repository = UsageBatchRepository(db)
    await repository.accept(batch)
    if commit:
        # The tracker owns this session: first durably accept the received usage.
        # No provider can be reached by replaying this envelope after a restart.
        await db.commit()
    row = await repository.accept(batch)
    if row.applied_at is None:
        await _write_ledgers(tracker, db, batch)
        row.applied_at = (await db.execute(select(func.clock_timestamp()))).scalar_one()
        await db.flush()
    if commit:
        await db.commit()
        acknowledge_usage(tracker, batch)
    else:
        _acknowledge_external(tracker, batch, db)
    if commit and settings.usage_limits_enabled:
        # No session or transaction remains around Redis invalidation.
        from src.domains.usage_limits.service import UsageLimitService

        with suppress(Exception):
            await UsageLimitService.invalidate_cache_static(tracker.user_id)
