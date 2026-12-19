"""What the voice doors read to keep one voice session at a time (owner rule 2026-12-16).

``live_session_awake`` is the reader the boot installs into
``domains/shared/voice_exclusivity`` for telephony; ``phone_call_in_progress``
is read by Live's own doors (a start, a wake, a rehearsal) — ``live`` already
imports ``telephony``, so this direction needs no seam.
"""

from __future__ import annotations

from uuid import UUID

from src.domains.live.session_store import LiveSessionStore
from src.domains.telephony.service import TelephonyService
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.database.session import get_db_context


async def live_session_awake(user_id: UUID) -> bool:
    """Whether the account holds an AWAKE Live session (a sleeping one holds no connection).

    Args:
        user_id: The account.

    Returns:
        True while a Live session of the account — a rehearsal included — is awake.
    """
    record = await LiveSessionStore(await get_redis_cache()).get(user_id)
    return record is not None and not record.in_standby


async def phone_call_in_progress(user_id: UUID) -> bool:
    """Whether a phone call of the account is genuinely under way, whoever it calls.

    The telephony guard's own reading: a row a lost webhook left active is probed
    and closed first, so a Live start is never refused for a call that is over.
    Read on a session of its own, committed before any vendor is probed (ADR-304).

    Args:
        user_id: The account.

    Returns:
        True while one of the account's calls is in flight.
    """
    async with get_db_context() as db:
        return await TelephonyService(db).call_in_flight(user_id)


__all__ = ["live_session_awake", "phone_call_in_progress"]
