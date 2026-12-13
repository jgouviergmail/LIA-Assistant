"""The banner's « something changed » signal, said after the commit (ADR-406).

A notice queued beside an archived message, or dismissed on another device, changes
what every open tab of the account shows. The signal carries no content — the tab
reads its page through the authenticated route — and leaves only once the write is
committed (``commit_signals``): told earlier, a tab would read the old page.
"""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from typing import Final

from sqlalchemy.ext.asyncio import AsyncSession

from src.infrastructure.async_utils import safe_fire_and_forget
from src.infrastructure.cache.user_channel import publish_to_user
from src.infrastructure.database.commit_signals import CommitSignal, arm_after_commit
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)

#: The live event's type; the web's ``useNotifications`` routes it to the banner's store.
NOTICES_CHANGED: Final = "notices_changed"

_PENDING: Final = "lia_notices_changed_pending"


def _merge(destination: dict[uuid.UUID, bool], source: Mapping[uuid.UUID, bool]) -> None:
    destination.update(source)


def _deliver(pending: dict[uuid.UUID, bool]) -> None:
    for user_id in pending:
        safe_fire_and_forget(
            _publish(user_id), name="notices_changed_signal", independent_of_graph=True
        )


def _without_loop(pending: dict[uuid.UUID, bool]) -> None:
    logger.debug("notices_changed_signal_without_loop", accounts=len(pending))


_SIGNAL: Final[CommitSignal[uuid.UUID, bool]] = CommitSignal(
    slot=_PENDING, merge=_merge, deliver=_deliver, no_loop=_without_loop
)


def arm_notices_changed(db: AsyncSession, user_id: uuid.UUID) -> None:
    """Tell the account's tabs that its banner changed, once ``db`` commits.

    Args:
        db: The session whose transaction queued or removed a notice.
        user_id: The account whose banner changed.
    """
    arm_after_commit(db, _SIGNAL, {user_id: True})


async def _publish(user_id: uuid.UUID) -> None:
    try:
        await publish_to_user(user_id, {"type": NOTICES_CHANGED})
    except Exception as exc:  # noqa: BLE001 — a lost signal is caught up at the next read
        logger.warning("notices_changed_signal_failed", error_type=type(exc).__name__)


__all__ = ["NOTICES_CHANGED", "arm_notices_changed"]
