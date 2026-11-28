"""What became of each sent SMS on a page: one read for the page, never a guess (spec 2026-11-18).

A conversation page holds received and sent SMS alike; a sent one is shown with its hand-off to
the iPhone as it reads NOW (``displayed_state``): « sending », « handed to your iPhone », « not
handed over — retry », « may have left ». The page reader reads the hand-offs of its own sent
rows in ONE statement, in its own session, after the page itself.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.sms.read_schemas import SmsView
from src.domains.sms.sending_models import SmsOutgoing
from src.domains.sms.sending_schemas import displayed_state, read_author, read_state


async def with_hand_offs(db: AsyncSession, owner: UUID, views: Sequence[SmsView]) -> list[SmsView]:
    """The page's views, each sent one carrying its hand-off; received ones unchanged.

    Args:
        db: The page's session.
        owner: The account whose page it is.
        views: The page, in its order.

    Returns:
        The same views in the same order.
    """
    sent = [view.id for view in views if view.direction == "out"]
    if not sent:
        return list(views)
    rows = (
        await db.scalars(
            select(SmsOutgoing).where(
                SmsOutgoing.user_id == owner, SmsOutgoing.message_id.in_(sent)
            )
        )
    ).all()
    now = datetime.now(UTC)
    by_message = {row.message_id: row for row in rows}
    shown: list[SmsView] = []
    for view in views:
        row = by_message.get(view.id)
        if row is None:
            shown.append(view)
            continue
        shown.append(
            view.model_copy(
                update={
                    "state": displayed_state(read_state(row.state), row.updated_at, now),
                    "author": read_author(row.author),
                    "in_reply_to_id": row.in_reply_to_id,
                    "error_code": row.error_code,
                }
            )
        )
    return shown
