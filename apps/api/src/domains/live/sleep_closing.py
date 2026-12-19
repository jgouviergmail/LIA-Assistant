"""A call closes the account's SLEEPING Live session, as a new Live start does (2026-12-16).

One voice session at a time (owner rule 2026-12-16): a session asleep holds no
provider connection and costs nothing, so it blocks nothing — and the next
start, a Live one or a call, closes it the way a superseded session closes
(its card, its relay). The boot installs :func:`close_sleeping_session` into
``domains/shared/voice_exclusivity``, which telephony calls before it dials.

Apart from ``activity`` on purpose: this module reads ``LiveService``, which
imports the start module that imports ``activity`` — the reader and the closer
in one module would close a cycle.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

import structlog

from src.core.i18n import normalize_language
from src.domains.live.service import LiveService
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)


@asynccontextmanager
async def _owned_service(user_id: UUID) -> AsyncIterator[tuple[LiveService, User] | None]:
    """A Live service on a session of its own, and the account; None when it is gone."""
    async with get_db_context() as db:
        user = await db.get(User, user_id)
        yield (LiveService(db), user) if user is not None else None


async def close_sleeping_session(user_id: UUID) -> None:
    """Close the account's Live session when it sleeps; leave an awake one, or none, alone.

    Never raises: a sleeping session holds no connection, so a closing that
    fails costs nothing, and its wake is refused while the call runs. The
    failure is logged by its type alone.

    Args:
        user_id: The account a call is about to dial for.
    """
    try:
        await _close(user_id)
    except Exception as exc:  # noqa: BLE001 - the call must not pay for a bookkeeping failure
        logger.warning("live_sleeping_session_not_closed", error_type=type(exc).__name__)


async def _close(user_id: UUID) -> None:
    async with _owned_service(user_id) as owned:
        if owned is None:
            return
        service, user = owned
        record = await (await service._store()).get(user_id)
        if record is None or not record.in_standby:
            return
        await service._supersede(user, record, language=normalize_language(user.language))


__all__ = ["close_sleeping_session"]
