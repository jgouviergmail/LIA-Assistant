"""Serialize administrative transitions, including a key whose row is still absent.

Consumers acquire their setting fences in key order, before account/resource
locks, and finish the transaction before any network wait. A fence is not a
permission: the caller still checks the effective deployment/operator policy.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import SYSTEM_SETTING_LOCK_SCOPE
from src.domains.system_settings.models import SystemSettingKey
from src.infrastructure.database.owner_lock import INSTANCE_OWNER, hold_owner_lock


async def lock_setting(db: AsyncSession, key: SystemSettingKey, *, shared: bool = False) -> None:
    """Hold one key's transaction fence even before its first INSERT.

    Args:
        db: Caller-owned session; commit/rollback releases the lock.
        key: Setting whose administrative transition must serialize.
        shared: Fence administrative updates without serializing policy readers.
    """
    await hold_owner_lock(
        db, f"{SYSTEM_SETTING_LOCK_SCOPE}:{key.value}", INSTANCE_OWNER, shared=shared
    )
