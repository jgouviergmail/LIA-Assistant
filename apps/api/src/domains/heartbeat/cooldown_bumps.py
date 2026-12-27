"""The cooldowns a delivered heartbeat notification starts (P5, ADR-276 D14).

A loop or a ticket the notification surfaced is not nudged again for a while; one the
decision saw and chose not to mention keeps its turn. So each bump runs only when the
delivered notification actually cited the source, and reads the ids the notification
carried. Malformed ids are skipped rather than failing the bump: the notification has
already gone out. Moved out of ``proactive_task`` unchanged (2026-12-26, file-size cap).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any
from uuid import UUID

import structlog

logger = structlog.get_logger(__name__)


def _parsed(raw_ids: Iterable[Any]) -> list[UUID]:
    """The ids that read as UUIDs, the others skipped."""
    parsed: list[UUID] = []
    for raw_id in raw_ids:
        try:
            parsed.append(UUID(str(raw_id)))
        except ValueError:
            continue
    return parsed


async def bump_used_workboard(db: Any, user_id: UUID, metadata: dict[str, Any]) -> None:
    """Start the cooldown on tickets a delivered notification surfaced (D14).

    Runs only when the decision actually used the WORKBOARD source: bumping at
    fetch time would silence a ticket the decision chose not to mention, which
    is the opposite of what a cooldown is for.

    Args:
        db: Session of the audit transaction.
        user_id: Whose board. Not decoration: it is the clause that stops an id
            from anywhere else touching somebody else's ticket.
        metadata: What the delivered notification carried.
    """
    ticket_ids = metadata.get("workboard_ticket_ids") or []
    if "WORKBOARD" not in metadata.get("sources_used", []) or not ticket_ids:
        return
    from src.domains.workboard.repository import WorkboardRepository

    parsed_ids = _parsed(ticket_ids)
    if parsed_ids:
        bumped = await WorkboardRepository(db).bump_nudged(parsed_ids, user_id=user_id)
        logger.info("workboard_nudge_bumped", user_id=str(user_id), count=bumped)


async def bump_used_open_loops(db: Any, user_id: UUID, metadata: dict[str, Any]) -> None:
    """Bump the nudge cooldown for loops a delivered notification surfaced (P5).

    Only runs when the decision actually used the OPEN_LOOPS source.

    Args:
        db: Session of the audit transaction.
        user_id: Whose loops.
        metadata: What the delivered notification carried.
    """
    open_loop_ids = metadata.get("open_loop_ids") or []
    if "OPEN_LOOPS" not in metadata.get("sources_used", []) or not open_loop_ids:
        return
    from src.domains.open_loops.repository import OpenLoopRepository

    parsed_ids = _parsed(open_loop_ids)
    if parsed_ids:
        await OpenLoopRepository(db).bump_nudged(parsed_ids, user_id=user_id)
        logger.info("open_loops_nudge_bumped", user_id=str(user_id), count=len(parsed_ids))


__all__ = ["bump_used_open_loops", "bump_used_workboard"]
