"""Focus sessions as LIA's own context may know them: a title, an instant, a duration.

Offered to ``domains/shared/private_sessions`` (the boot installs it). A session
counts once its owner started its clock, and while its words still exist: an
erased or discarded one is gone for the context too. The title is the session's
(a step continuing it carries the same), the duration the measured active time
— pauses excluded. Nothing else of the words leaves this module.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.sql import ColumnElement

from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.focus.content import duration_of, session_of
from src.domains.focus.models import FocusInterval
from src.domains.shared.display_queries import read_display_page
from src.domains.shared.private_sessions import SessionItem, SessionReading
from src.infrastructure.database.session import get_db_context

#: The phases a session reaches only once its owner started its clock.
_STARTED = ("active", "paused", "ended", "stopped")


def _item(
    identity: UUID,
    started_at: datetime | None,
    deadline_at: datetime | None,
    content: str | None,
    now: datetime,
) -> SessionItem:
    """Project a readable interval without exposing its other private words."""
    if started_at is None:
        raise ValueError("A readable Focus session must have started")
    measured = duration_of(content, now, deadline_at)
    return SessionItem(
        title=session_of(content, identity).title,
        started_at=started_at,
        seconds=round(measured.elapsed_seconds) if measured else None,
    )


async def read_focus_sessions(
    *, user_id: UUID, since: datetime, limit: int
) -> SessionReading | None:
    """The person's sessions started since ``since``, newest first.

    Args:
        user_id: The person.
        since: The start of the window.
        limit: The most recent sessions to read; the total counts them all.

    Returns:
        The exact total and the sessions read, or None while Focus is switched off.
    """
    if not await is_capability_enabled(PlatformCapability.FOCUS):
        return None
    now: ColumnElement[datetime] = func.clock_timestamp()
    readable = (
        FocusInterval.user_id == user_id,
        FocusInterval.started_at >= since,
        FocusInterval.phase.in_(_STARTED),
        FocusInterval.deleted_at.is_(None),
        FocusInterval.content_encrypted.is_not(None),
        FocusInterval.expires_at > now,
    )
    async with get_db_context() as db:
        items, total = await read_display_page(
            db,
            select(
                FocusInterval.id,
                FocusInterval.started_at,
                FocusInterval.deadline_at,
                FocusInterval.content_encrypted,
                now,
            )
            .where(*readable)
            .order_by(FocusInterval.started_at.desc(), FocusInterval.id.desc()),
            decode=lambda row: _item(row[0], row[1], row[2], row[3], row[4]),
            query="",
            text_of=lambda _item: (),
            limit=limit,
        )
    return SessionReading(total=total, items=tuple(items))
