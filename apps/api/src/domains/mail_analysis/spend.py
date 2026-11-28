"""What the inbox analysis cost, read from the billing ledger (``token_usage_logs``).

Two reads of what was BILLED, never re-priced: what an analysed mail cost lately — the sorts
and the briefs over the last days (``MAIL_ANALYSIS_ESTIMATE_DAYS``) divided by the sorts, the
person's own when they have any, else the instance's; the estimate of the whole inbox prices
a mail at it — and what the person's analysis cost since an instant, which the panel shows
beside the mails it analysed (every cost the platform pays is shown to the person it was paid
for). The calls are known by their two nodes (``SORT_NODE``, ``BRIEF_NODE``).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Final
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import MAIL_ANALYSIS_ESTIMATE_DAYS
from src.domains.chat.models import TokenUsageLog
from src.domains.mail_analysis.brief import BRIEF_NODE
from src.domains.mail_analysis.sort import SORT_NODE
from src.infrastructure.database.session import get_db_context

#: The nodes the analysis' calls are billed under.
_NODES: Final = (SORT_NODE, BRIEF_NODE)


async def cost_per_mail(user_id: UUID, *, now: datetime) -> float | None:
    """What one analysed mail cost lately, in euros; None when nothing was billed yet.

    Args:
        user_id: The person, whose own spend is read first.
        now: The instant the window ends at.

    Returns:
        The billed sorts and briefs over the window, per sort.
    """
    since = now - timedelta(days=MAIL_ANALYSIS_ESTIMATE_DAYS)
    async with get_db_context() as db:
        for owner in (user_id, None):
            filters = [TokenUsageLog.node_name.in_(_NODES), TokenUsageLog.created_at >= since]
            if owner is not None:
                filters.append(TokenUsageLog.user_id == owner)
            spent, sorts = (
                await db.execute(
                    select(
                        func.coalesce(func.sum(TokenUsageLog.cost_eur), 0),
                        func.count().filter(TokenUsageLog.node_name == SORT_NODE),
                    ).where(*filters)
                )
            ).one()
            if sorts:
                return float(spent) / int(sorts)
    return None


async def spent_since(db: AsyncSession, user_id: UUID, *, since: datetime) -> float:
    """What the person's analysis was billed since ``since``, in euros.

    Args:
        db: The caller's session (a read).
        user_id: The person.
        since: The instant the sum starts at.

    Returns:
        The billed cost of every sort and brief of theirs since then.
    """
    spent = await db.scalar(
        select(func.coalesce(func.sum(TokenUsageLog.cost_eur), 0)).where(
            TokenUsageLog.user_id == user_id,
            TokenUsageLog.node_name.in_(_NODES),
            TokenUsageLog.created_at >= since,
        )
    )
    return float(spent or 0)


__all__ = ["cost_per_mail", "spent_since"]
