"""THE door that queues a notice in the banner, and the two that take one out (ADR-406).

A notice is queued by the chain that delivered the notification, in the transaction
that wrote its record (the archived message, the stored SMS), so the two commit or
fail together; the caller commits. Every write arms ONE content-free signal for the
account's tabs, sent after the commit.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.domains.notifications.models import NotificationNotice
from src.domains.notifications.notice_signal import arm_notices_changed
from src.domains.shared.notification_events import NotificationEvent
from src.infrastructure.observability.metrics_registry import (
    notification_notices_dismissed_total,
    notification_notices_posted_total,
)


async def post_notice(
    db: AsyncSession,
    *,
    user_id: UUID,
    event: NotificationEvent,
    message_id: UUID | None = None,
    sms_message_id: UUID | None = None,
) -> bool:
    """Queue one unread notice pointing at its record; the caller commits.

    One notice per record: a replayed delivery inserts nothing. Past the account's
    ceiling the oldest notices leave the banner (their records stay where they are).

    Args:
        db: The session that wrote the record.
        user_id: The account the notice waits for.
        event: What it is about.
        message_id: The chat message it points at.
        sms_message_id: The received SMS it points at.

    Returns:
        True when a new notice was queued.

    Raises:
        ValueError: Not exactly one record was named.
    """
    if (message_id is None) == (sms_message_id is None):
        raise ValueError("a notice points at exactly one record")
    inserted = (
        await db.execute(
            pg_insert(NotificationNotice)
            .values(
                user_id=user_id,
                event=event.value,
                message_id=message_id,
                sms_message_id=sms_message_id,
            )
            .on_conflict_do_nothing()
            .returning(NotificationNotice.id)
        )
    ).scalar_one_or_none()
    if inserted is None:
        return False
    beyond = (
        select(NotificationNotice.id)
        .where(NotificationNotice.user_id == user_id)
        .order_by(NotificationNotice.created_at.desc(), NotificationNotice.id.desc())
        .offset(settings.notification_notices_max_per_user)
    )
    await db.execute(delete(NotificationNotice).where(NotificationNotice.id.in_(beyond)))
    arm_notices_changed(db, user_id)
    # Counted at the write (the caller commits; a rollback is rare): a trend, not a total.
    notification_notices_posted_total.labels(event=event.value).inc()
    return True


async def dismiss_notice(db: AsyncSession, *, user_id: UUID, notice_id: UUID) -> bool:
    """Take one notice out of the banner; the caller commits.

    Args:
        db: The session to write with.
        user_id: The account asking: another account's notice is never touched.
        notice_id: The notice.

    Returns:
        True when it was there (a second press, or another device, finds nothing).
    """
    removed = (
        await db.execute(
            delete(NotificationNotice)
            .where(NotificationNotice.id == notice_id, NotificationNotice.user_id == user_id)
            .returning(NotificationNotice.id)
        )
    ).scalar_one_or_none()
    if removed is None:
        return False
    arm_notices_changed(db, user_id)
    notification_notices_dismissed_total.labels(mode="one").inc()
    return True


async def dismiss_notices(db: AsyncSession, *, user_id: UUID, up_to: datetime) -> int:
    """« Mark all as read »: every notice that had arrived when the page was read.

    Bounded by the page's ``as_of``, so a notice arriving between the read and the
    press stays in the banner. The caller commits.

    Args:
        db: The session to write with.
        user_id: The account asking.
        up_to: The ``as_of`` of the page the person read.

    Returns:
        How many notices left the banner.
    """
    removed = (
        (
            await db.execute(
                delete(NotificationNotice)
                .where(
                    NotificationNotice.user_id == user_id,
                    NotificationNotice.created_at <= up_to,
                )
                .returning(NotificationNotice.id)
            )
        )
        .scalars()
        .all()
    )
    if removed:
        arm_notices_changed(db, user_id)
        notification_notices_dismissed_total.labels(mode="all").inc(len(removed))
    return len(removed)


__all__ = ["dismiss_notice", "dismiss_notices", "post_notice"]
