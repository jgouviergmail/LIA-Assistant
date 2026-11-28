"""One native lock order and immutable capability snapshot for private rehearsal."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.feature_switches.guard import require_capability_fresh
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.system_settings.fence import lock_setting
from src.domains.system_settings.models import SystemSetting, SystemSettingKey
from src.domains.training.features import TrainingPolicy, training_policy
from src.domains.training.repository import lock_owner
from src.domains.training.types import TrainingFeature
from src.domains.workboard.mutation_fence import lock_mutation_ticket


@dataclass(frozen=True)
class TrainingAuthority:
    """A capability's off/on cycle changes the authority even when enabled again."""

    now: datetime
    capability_revision: int
    source_revision: int | None
    live_revision: int | None


async def _require_new_act(
    db: AsyncSession,
    policy: TrainingPolicy | None,
    keys: list[SystemSettingKey],
    ticket: UUID | None,
    live: bool,
) -> None:
    """Fence all relevant switches in a global order before checking current permission."""
    if policy is None:
        raise ValueError("training_feature_required")
    for key in sorted(keys, key=lambda item: item.value):
        await lock_setting(db, key)
    await require_capability_fresh(db, policy.capability)
    if ticket is not None:
        await require_capability_fresh(db, PlatformCapability.WORKBOARD)
    if live:
        await require_capability_fresh(db, PlatformCapability.LIVE)


async def lock_authority(
    db: AsyncSession,
    owner: UUID,
    *,
    new_act: bool = False,
    ticket: UUID | None = None,
    feature: TrainingFeature | None = None,
    live: bool = False,
) -> TrainingAuthority:
    """Lock settings, native accounts/pairs/source, then the private owner fence.

    Args:
        db: Caller-owned short transaction, never retained across a provider wait.
        owner: Authenticated account.
        new_act: Whether this operation needs the capability enabled.
        ticket: Explicit native context whose current authority must be rechecked.

    Returns:
        Current capability revisions and database time sampled after the locks.
    """
    policy = training_policy(feature) if feature is not None else None
    keys = [policy.setting_key] if policy else []
    if ticket is not None:
        keys.append(SystemSettingKey.CAPABILITY_WORKBOARD_ENABLED)
    if live:
        keys.append(SystemSettingKey.CAPABILITY_LIVE_ENABLED)
    if new_act:
        await _require_new_act(db, policy, keys, ticket, live)
    if ticket is not None:
        await lock_mutation_ticket(db, owner, ticket)
    now = await lock_owner(db, owner)
    revisions = {
        row.key: row.revision
        for row in (
            await db.scalars(select(SystemSetting).where(SystemSetting.key.in_(keys)))
        ).all()
    }
    return TrainingAuthority(
        now,
        revisions.get(policy.setting_key, 0) if policy else 0,
        revisions.get(SystemSettingKey.CAPABILITY_WORKBOARD_ENABLED, 0) if ticket else None,
        revisions.get(SystemSettingKey.CAPABILITY_LIVE_ENABLED, 0) if live else None,
    )
