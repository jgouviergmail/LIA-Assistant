"""Owner-only attempt projection and bounded cross-worker cancellation observation."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.retention import published_deadline
from src.core.security.utils import decrypt_data
from src.domains.chat.batch_models import UsagePersistenceBatch
from src.domains.chat.models import MessageTokenSummary
from src.domains.focus.attempt_models import FocusAttempt, FocusExecution
from src.domains.focus.attempt_repository import interval_authorizes
from src.domains.focus.attempt_schemas import AttemptView, CoachAnswer
from src.domains.focus.errors import refuse
from src.domains.focus.models import FocusInterval
from src.domains.focus.repository import database_now
from src.domains.system_settings.models import SystemSetting, SystemSettingKey
from src.domains.system_settings.registry import decode_bool
from src.domains.users.models import User
from src.domains.workboard.detail_queries import read_visible


async def source_visible(db: AsyncSession, owner: UUID, payload: FocusAttempt) -> bool:
    """A deleted FK does not turn source-derived text into source-independent text."""
    return payload.source_kind == "none" or (
        payload.source_kind == "ticket"
        and payload.source_ticket_id is not None
        and await read_visible(db, payload.source_ticket_id, owner) is not None
    )


async def read_attempt(db: AsyncSession, owner: UUID, identity: UUID) -> AttemptView:
    """Retained proposals depend on expiry and source ACL, never a new-call switch."""
    execution = await db.scalar(
        select(FocusExecution).where(FocusExecution.id == identity, FocusExecution.user_id == owner)
    )
    if execution is None:
        refuse("focus_attempt_unavailable", 404)
    payload = await db.get(FocusAttempt, identity)
    now = await database_now(db)
    answer = None
    deadline = None
    if (
        payload is not None
        and payload.expires_at > now
        and execution.revoked_at is None
        and await source_visible(db, owner, payload)
    ):
        deadline = published_deadline(payload.expires_at)
        if payload.result_encrypted:
            answer = CoachAnswer.model_validate_json(decrypt_data(payload.result_encrypted))
    summary = await db.scalar(
        select(MessageTokenSummary).where(
            MessageTokenSummary.run_id == execution.run_id, MessageTokenSummary.user_id == owner
        )
    )
    usage_state = execution.usage_state
    if usage_state == "pending" and summary is not None:
        unapplied = await db.scalar(
            select(UsagePersistenceBatch.id)
            .where(
                UsagePersistenceBatch.run_id == execution.run_id,
                UsagePersistenceBatch.user_id == owner,
                UsagePersistenceBatch.applied_at.is_(None),
            )
            .limit(1)
        )
        if unapplied is None:
            usage_state = "available"
    return AttemptView(
        id=identity,
        interval_id=execution.interval_id,
        purpose=payload.purpose if payload is not None else None,
        run_id=execution.run_id,
        phase=execution.phase,
        outcome=execution.outcome,
        revoked=execution.revoked_at is not None,
        usage_state=usage_state,
        decision_available=execution.decision_available,
        cost_eur=(
            float(summary.total_cost_eur)
            if summary is not None and usage_state == "available"
            else None
        ),
        answer=answer,
        expires_at=deadline,
    )


async def may_continue(db: AsyncSession, identity: UUID) -> bool:
    """Observe revocation without holding any connection over the next polling delay."""
    execution = await db.get(FocusExecution, identity)
    payload = await db.get(FocusAttempt, identity)
    if (
        execution is None
        or payload is None
        or execution.revoked_at is not None
        or execution.closed_at is not None
    ):
        return False
    owner = await db.get(User, execution.user_id)
    interval = await db.get(FocusInterval, execution.interval_id)
    now = await database_now(db)
    if owner is None or not owner.is_active or owner.is_deleted or interval is None:
        return False
    if not interval_authorizes(execution, payload, interval, now):
        return False
    if not await _policies_unchanged(db, execution):
        return False
    return await source_visible(db, execution.user_id, payload)


async def _policies_unchanged(db: AsyncSession, execution: FocusExecution) -> bool:
    """Observe the same capability revisions captured by the fenced reservation."""
    policies = [
        (
            SystemSettingKey.CAPABILITY_FOCUS_ENABLED,
            settings.focus_enabled,
            execution.focus_revision,
        ),
        (
            SystemSettingKey.CAPABILITY_FOCUS_COACHING_ENABLED,
            settings.focus_coaching_enabled,
            execution.coaching_revision,
        ),
    ]
    if execution.source_revision is not None:
        policies.append(
            (
                SystemSettingKey.CAPABILITY_WORKBOARD_ENABLED,
                settings.workboard_enabled,
                execution.source_revision,
            )
        )
    for key, enabled, revision in policies:
        row = await db.scalar(select(SystemSetting).where(SystemSetting.key == key))
        if (
            not enabled
            or (row is not None and not decode_bool(row.value))
            or (row.revision if row else 0) != revision
        ):
            return False
    return True
