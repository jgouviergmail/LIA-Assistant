"""The person's switch: off by default, and off whenever what is stored cannot be read.

Turning it off removes the door, never the keys (ADR-280): they stay listed and revocable, and a
device is refused until the switch is on again.
"""

from __future__ import annotations

from collections.abc import Mapping
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StrictBool, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.feature_switches.guard import require_capability_fresh
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.ingestion.authority import lock_active_owner


class ExternalAccessPreferences(BaseModel):
    """The stored switch, read strictly."""

    model_config = ConfigDict(frozen=True)

    enabled: StrictBool = False

    @classmethod
    def from_stored(cls, value: object) -> ExternalAccessPreferences:
        """Read the stored value, failing closed.

        Args:
            value: ``users.external_access_preferences`` as loaded.

        Returns:
            The preferences; disabled when the value is absent or unreadable.
        """
        if not isinstance(value, Mapping):
            return cls()
        try:
            return cls.model_validate(dict(value))
        except ValidationError:
            return cls()


async def set_external_access_enabled(
    db: AsyncSession, owner_id: UUID, enabled: bool
) -> ExternalAccessPreferences:
    """Turn the person's switch, on a locked account row, as a new dict.

    Turning it on is an act the operator's switch must allow; turning it off never is.

    Args:
        db: The request's session.
        owner_id: The account.
        enabled: The switch's new state.

    Returns:
        The stored preferences.
    """
    owner = await lock_active_owner(db, owner_id)
    if enabled:
        await require_capability_fresh(db, PlatformCapability.EXTERNAL_ACCESS)
    stored = owner.external_access_preferences
    current = dict(stored) if isinstance(stored, Mapping) else {}
    # A NEW dict: an in-place JSONB mutation is silently never written.
    owner.external_access_preferences = {**current, "enabled": enabled}
    await db.commit()
    return ExternalAccessPreferences(enabled=enabled)
