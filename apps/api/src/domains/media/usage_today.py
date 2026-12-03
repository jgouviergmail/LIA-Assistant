"""What Media's AI cost its reader today, by function (ADR-401 amendment 2026-12-02).

Every Media model call belongs to a paid gesture that left a durable receipt
(`media_ai_requests`, section 15) and is in the usage ledger under that receipt's run. This
reads the day back by function: the receipt says which function the reader asked for, the
ledger says what it read, wrote and cost. Media calls a model only when asked: every line
is a gesture's.
"""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import MEDIA_CURATOR_LLM_TYPE, MEDIA_TRANSLATION_LLM_TYPE
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.chat.models import TokenUsageLog
from src.domains.media.ai.request_models import MediaAIRequest
from src.domains.media.api_access import MEDIA_ABILITY, rate_limit_reads
from src.domains.shared.usage_today import UsageLine, UsageToday, usage_day, usage_today
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context

#: A paid call whose receipt is gone: counted, since it was billed, under no function.
OTHER_FEATURE = "other"

router = APIRouter(prefix="/usage")


async def read_media_usage_today(db: AsyncSession, owner: UUID, *, now: datetime) -> UsageToday:
    """The day's Media model work for one account, one line per function.

    Args:
        db: The caller's short read transaction.
        owner: The account whose day is read.
        now: The instant the day is read at.

    Returns:
        One line per function asked for today; Media has no allowance of its own.
    """
    start, end = usage_day(now)
    feature = func.coalesce(MediaAIRequest.feature, OTHER_FEATURE)
    rows = (
        await db.execute(
            select(
                feature.label("feature"),
                func.count(),
                func.coalesce(func.sum(TokenUsageLog.prompt_tokens), 0),
                func.coalesce(func.sum(TokenUsageLog.completion_tokens), 0),
                func.coalesce(func.sum(TokenUsageLog.cost_eur), 0),
            )
            .select_from(TokenUsageLog)
            # A receipt erased with its account's content leaves its billed call: still counted.
            .outerjoin(
                MediaAIRequest,
                (MediaAIRequest.run_id == TokenUsageLog.run_id) & (MediaAIRequest.user_id == owner),
            )
            .where(
                TokenUsageLog.user_id == owner,
                TokenUsageLog.created_at >= start,
                TokenUsageLog.created_at < end,
                TokenUsageLog.llm_type.in_((MEDIA_CURATOR_LLM_TYPE, MEDIA_TRANSLATION_LLM_TYPE)),
            )
            .group_by(feature)
            .order_by(feature)
        )
    ).all()
    lines = tuple(
        UsageLine(
            feature=row.feature,
            trigger="asked",
            calls=row[1],
            input_tokens=row[2],
            output_tokens=row[3],
            cost_eur=Decimal(row[4]),
        )
        for row in rows
    )
    return usage_today(lines, now=now)


@router.get(
    "/today",
    response_model=UsageToday,
    dependencies=[*MEDIA_ABILITY, Depends(rate_limit_reads)],
)
async def get_usage_today(
    user: User = Depends(get_current_active_session_for_stream),
) -> UsageToday:
    """What Media's AI cost this account today: the foot of a page the section's switch opens."""
    async with get_db_context() as db:
        return await read_media_usage_today(db, user.id, now=datetime.now(UTC))
