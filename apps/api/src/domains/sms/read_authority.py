"""The one gate before any read of the SMS archive: owner, switch, and consent when it applies.

Its own module so every reader — the read service, the thread grouping, the identity store, the
summaries — reaches it without importing one another (no import cycle hides behind it).
"""

from typing import Final
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import AuthorizationError
from src.domains.feature_switches.guard import require_capability_fresh
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.sms.preferences import SmsPreferences
from src.domains.users.models import User

#: An assistant read without the person's SMS consent: the code its refusal carries,
#: shared with every reader that tells it apart (ADR-357).
SMS_CONSENT_REQUIRED: Final = "SMS_CONSENT_REQUIRED"


async def require_read(db: AsyncSession, owner: UUID, *, assistant: bool = False) -> User:
    """Check that the owner may read their archive now, and return them.

    A short shared owner fence: no provider I/O while held. Withdrawal and erase acquire the
    exclusive counterpart, so a publication cannot straddle them.

    Args:
        db: The reader's session.
        owner: The account.
        assistant: The assistant reads, which needs the person's SMS consent.

    Returns:
        The account row, read under a shared lock.

    Raises:
        AuthorizationError: An inactive owner (``FORBIDDEN``), SMS switched off, or no consent
            for an assistant read (``SMS_CONSENT_REQUIRED``).
    """
    actor = await db.scalar(
        select(User)
        .where(User.id == owner, User.is_active.is_(True), User.deleted_at.is_(None))
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    if actor is None:
        raise AuthorizationError(detail={"error_code": "FORBIDDEN"})
    await require_capability_fresh(db, PlatformCapability.SMS)
    if assistant and not SmsPreferences.from_stored(actor.sms_preferences).assistant_enabled:
        raise AuthorizationError(detail={"error_code": SMS_CONSENT_REQUIRED})
    return actor
