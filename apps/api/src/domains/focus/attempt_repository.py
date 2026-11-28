"""Short SQL ownership and policy fences for one explicitly paid coaching attempt."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.feature_switches.guard import require_capability_fresh
from src.domains.feature_switches.registry import CAPABILITY_SPECS, PlatformCapability
from src.domains.focus.attempt_models import FocusAttempt, FocusExecution
from src.domains.focus.errors import refuse
from src.domains.focus.models import FocusInterval
from src.domains.focus.policy import settle_interval
from src.domains.focus.repository import database_now, lock_owner, timing
from src.domains.system_settings.fence import lock_setting
from src.domains.system_settings.models import SystemSetting, SystemSettingKey
from src.domains.workboard.mutation_fence import lock_mutation_ticket


@dataclass(frozen=True)
class AttemptAuthority:
    """Fresh post-lock authority snapshot, retained across the isolated provider wait."""

    now: datetime
    focus_revision: int
    coaching_revision: int
    source_revision: int | None


def purpose_allowed(purpose: str, phase: str) -> bool:
    """Use one state/purpose vocabulary at admission, dispatch and publication."""
    return phase in {
        "prepare": {"prepared"},
        "help": {"active", "paused"},
        "recap": {"ended", "stopped"},
    }.get(purpose, set())


def interval_authorizes(
    execution: FocusExecution, payload: FocusAttempt, interval: FocusInterval | None, now: datetime
) -> bool:
    """A changed, erased or expired private context cannot authorize more model work."""
    if interval is None:
        return False
    return (
        interval.generation == execution.generation
        and interval.deleted_at is None
        and interval.expires_at > now
        and payload.expires_at > now
        and purpose_allowed(payload.purpose, settle_interval(timing(interval), "read", now).phase)
    )


def authority_matches(execution: FocusExecution, authority: AttemptAuthority) -> bool:
    """Turning a capability off and back on never revives its previous consent."""
    return (execution.focus_revision, execution.coaching_revision, execution.source_revision) == (
        authority.focus_revision,
        authority.coaching_revision,
        authority.source_revision,
    )


async def lock_attempt_authority(
    db: AsyncSession, owner: UUID, ticket: UUID | None = None
) -> AttemptAuthority:
    """Setting keys precede native accounts/pairs/source and the focus owner fence."""
    capabilities = [PlatformCapability.FOCUS, PlatformCapability.FOCUS_COACHING]
    if ticket is not None:
        capabilities.append(PlatformCapability.WORKBOARD)
    for capability in sorted(
        capabilities, key=lambda item: CAPABILITY_SPECS[item].setting_key.value
    ):
        await lock_setting(db, CAPABILITY_SPECS[capability].setting_key)
        await require_capability_fresh(db, capability)
    if ticket is not None:
        await lock_mutation_ticket(db, owner, ticket)
    await lock_owner(db, owner)
    rows = {
        row.key: row.revision
        for row in (
            await db.scalars(
                select(SystemSetting).where(
                    SystemSetting.key.in_(
                        (
                            SystemSettingKey.CAPABILITY_FOCUS_ENABLED,
                            SystemSettingKey.CAPABILITY_FOCUS_COACHING_ENABLED,
                            SystemSettingKey.CAPABILITY_WORKBOARD_ENABLED,
                        )
                    )
                )
            )
        ).all()
    }
    return AttemptAuthority(
        await database_now(db),
        rows.get(SystemSettingKey.CAPABILITY_FOCUS_ENABLED, 0),
        rows.get(SystemSettingKey.CAPABILITY_FOCUS_COACHING_ENABLED, 0),
        rows.get(SystemSettingKey.CAPABILITY_WORKBOARD_ENABLED, 0) if ticket else None,
    )


async def owned_execution(db: AsyncSession, owner: UUID, identity: UUID) -> FocusExecution:
    """Operational discovery never joins through an erased interval or payload."""
    row = await db.scalar(
        select(FocusExecution)
        .where(FocusExecution.id == identity, FocusExecution.user_id == owner)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is None:
        refuse("focus_attempt_unavailable", 404)
    return row
