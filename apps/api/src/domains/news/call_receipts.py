"""Atomic attachment of a native usage receipt, then independent debt reconciliation."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import NEWS_SPEND_LOCK_SCOPE
from src.core.repository import BaseRepository
from src.domains.chat.batch_models import UsagePersistenceBatch
from src.domains.chat.batch_repository import UsageBatchConflict, UsageBatchRepository
from src.domains.chat.tracking_batch import UsageBatch
from src.domains.news.consultations import news_run_id
from src.domains.news.job_models import NewsJobCall
from src.domains.news.job_state import NewsCallState
from src.infrastructure.database.owner_lock import INSTANCE_OWNER, hold_owner_lock


def _validate_receipt(call: NewsJobCall, batch: UsageBatch) -> Decimal:
    """One call may pay one native model envelope, never another owner's or run's usage."""
    if (
        batch.user_id != call.user_id
        or batch.run_id != news_run_id(call.billing_run_id)
        or batch.session_id != "news"
        or batch.conversation_id is not None
        or len(batch.nodes) != 1
        or batch.google
        or batch.images
        or batch.tts
        or batch.messages
        or batch.received_at.tzinfo is None
    ):
        raise UsageBatchConflict("news_usage_identity_conflict")
    amount = Decimal(str(batch.nodes[0].cost_eur))
    if not amount.is_finite() or amount < 0:
        raise UsageBatchConflict("news_usage_amount_invalid")
    return amount


class NewsCallReceipts(BaseRepository[NewsJobCall]):
    """Financial debt needs neither an active account nor a current publication claim."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, NewsJobCall)

    async def _locked(self, identity: UUID) -> NewsJobCall:
        """Keep the instance-before-call order; never lock the erased content's job."""
        await hold_owner_lock(self.db, NEWS_SPEND_LOCK_SCOPE, INSTANCE_OWNER)
        call = await self.db.scalar(
            select(NewsJobCall)
            .where(NewsJobCall.id == identity)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if call is None:
            raise UsageBatchConflict("news_call_missing")
        return call

    async def receive(self, identity: UUID, batch: UsageBatch, *, complete: bool = True) -> UUID:
        """Accept usage and link it atomically; acknowledgment alone never releases the hold."""
        call = await self._locked(identity)
        _validate_receipt(call, batch)
        if call.state not in (
            NewsCallState.DISPATCHED,
            NewsCallState.UNKNOWN,
            NewsCallState.RECEIVED,
            NewsCallState.APPLIED,
        ):
            raise UsageBatchConflict("news_call_was_not_dispatched")
        if call.native_batch_id is not None and call.native_batch_id != batch.id:
            raise UsageBatchConflict("news_call_receipt_conflict")
        if call.native_batch_id is not None and call.usage_complete != complete:
            raise UsageBatchConflict("news_call_finality_conflict")
        await UsageBatchRepository(self.db).accept(batch)
        if call.state != NewsCallState.APPLIED:
            call.native_batch_id = batch.id
            call.usage_complete = complete
            call.received_at = batch.received_at
            call.state = NewsCallState.RECEIVED
        await self.db.flush()
        return batch.id

    async def reconcile(self, identity: UUID, native_batch_id: UUID) -> bool:
        """Replace the bound only after the native ledger's atomic applied acknowledgment."""
        call = await self._locked(identity)
        if call.native_batch_id != native_batch_id:
            raise UsageBatchConflict("news_call_receipt_conflict")
        receipt = await self.db.get(UsagePersistenceBatch, native_batch_id, populate_existing=True)
        if receipt is None or receipt.applied_at is None:
            return False
        batch = UsageBatch.model_validate_json(receipt.envelope)
        amount = _validate_receipt(call, batch)
        if not call.usage_complete:
            # The known partial invoice was paid, but it does not prove that the
            # provider stopped. Keep the whole conservative hold without a TTL.
            return False
        if call.state == NewsCallState.APPLIED:
            return True
        call.actual_eur = amount
        call.received_at = batch.received_at
        call.settled_at = receipt.applied_at
        call.state = NewsCallState.APPLIED
        await self.db.flush()
        return True

    async def mark_unknown(self, identity: UUID) -> None:
        """Close this worker's uncertain attempt even after its publication job was erased.

        Only the executor which has joined/cancelled its call invokes this door.
        A late receipt always wins; no reservation is released and no age-based
        maintenance invokes it. Operator recovery needs proof the worker stopped.
        """
        call = await self._locked(identity)
        if call.state == NewsCallState.DISPATCHED:
            call.state = NewsCallState.UNKNOWN
            await self.db.flush()

    async def release_not_sent(self, identity: UUID, *, now: datetime) -> NewsJobCall:
        """File proof supplied by the owning executor, never inferred from elapsed time.

        A received invoice wins over this proof. Repeating an acknowledged release
        is harmless, including when the account or the job has since disappeared.
        """
        call = await self._locked(identity)
        if call.state == NewsCallState.DISPATCHED:
            call.state, call.settled_at = NewsCallState.RELEASED, now
            await self.db.flush()
        return call
