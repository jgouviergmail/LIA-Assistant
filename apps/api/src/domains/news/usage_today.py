"""What News cost its reader today, by function (ADR-402 amendment (h)).

Every paid News call is already in the usage ledger under its job's run (`news:<job>`), and
every category judgement under the slot the decision door files it under (`JEV_USAGES`, the
one spelling ``jev_runtime`` writes). This reads the day back by
function: the job says what the call was for and who started it, the ledger says what it
read, wrote and cost. Nothing is counted here that the account's statistics do not count.
"""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import ColumnElement, String, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import NEWS_ARTICLE_SLOT, NEWS_CURATOR_SLOT, NEWS_TRANSLATION_SLOT
from src.domains.chat.models import TokenUsageLog
from src.domains.llm_config.jev_registry import JEV_USAGES
from src.domains.news.consultations import NEWS_RUN_PREFIX
from src.domains.news.job_models import NewsJob
from src.domains.news.job_state import NewsWorkClass
from src.domains.news.labels.verdict import USAGE
from src.domains.news.preferences import NewsPreferencesService
from src.domains.shared.usage_today import (
    UsageLine,
    UsageToday,
    UsageTrigger,
    usage_day,
    usage_today,
)

#: The judgement that files an article under categories: a decision request, no job.
CATEGORIES_FEATURE = "categories"
#: A paid call whose job record is gone: counted, since it was billed, under no function.
OTHER_FEATURE = "other"
#: Where a category judgement's row is filed: the usage's slot, never the usage's own name.
_JUDGED_AS = JEV_USAGES[USAGE].llm_type

_SLOTS = (NEWS_TRANSLATION_SLOT, NEWS_CURATOR_SLOT, NEWS_ARTICLE_SLOT)
_SUMS = (
    func.count(),
    func.coalesce(func.sum(TokenUsageLog.prompt_tokens), 0),
    func.coalesce(func.sum(TokenUsageLog.completion_tokens), 0),
    func.coalesce(func.sum(TokenUsageLog.cost_eur), 0),
)


def _in_day(owner: UUID, now: datetime) -> tuple[ColumnElement[bool], ...]:
    """The account's ledger rows of the day the allowance is counted on."""
    start, end = usage_day(now)
    return (
        TokenUsageLog.user_id == owner,
        TokenUsageLog.created_at >= start,
        TokenUsageLog.created_at < end,
    )


def _line(feature: str, trigger: UsageTrigger, sums: tuple[int, int, int, Decimal]) -> UsageLine:
    calls, read, written, cost = sums
    return UsageLine(
        feature=feature,
        trigger=trigger,
        calls=calls,
        input_tokens=read,
        output_tokens=written,
        cost_eur=Decimal(cost),
    )


async def read_news_usage_today(db: AsyncSession, owner: UUID, *, now: datetime) -> UsageToday:
    """The day's News model work for one account, one line per function and trigger.

    Args:
        db: The caller's short read transaction.
        owner: The account whose day is read.
        now: The instant the day is read at.

    Returns:
        The acts' lines in the order of their functions, the category judgements after
        them, with the account's daily News allowance.
    """
    in_day = _in_day(owner, now)
    asked = func.coalesce(NewsJob.work_class == NewsWorkClass.INTERACTIVE, False)
    # As stored text: a coalesced enum column would read « other » as a member it has not.
    feature = func.coalesce(cast(NewsJob.operation, String), OTHER_FEATURE)
    acts = (
        await db.execute(
            select(feature.label("feature"), asked.label("asked"), *_SUMS)
            .select_from(TokenUsageLog)
            # A job erased with its content leaves its billed call: it is still counted.
            .outerjoin(
                NewsJob,
                (TokenUsageLog.run_id == NEWS_RUN_PREFIX + cast(NewsJob.id, String))
                & (NewsJob.user_id == owner),
            )
            .where(*in_day, TokenUsageLog.llm_type.in_(_SLOTS))
            .group_by(feature, asked)
            .order_by(feature, asked)
        )
    ).all()
    lines = [
        _line(row.feature, "asked" if row.asked else "automatic", (row[2], row[3], row[4], row[5]))
        for row in acts
    ]
    judged = (
        await db.execute(select(*_SUMS).where(*in_day, TokenUsageLog.llm_type == _JUDGED_AS))
    ).one()
    if judged[0]:
        lines.append(
            _line(CATEGORIES_FEATURE, "automatic", (judged[0], judged[1], judged[2], judged[3]))
        )
    preferences = await NewsPreferencesService(db).read_preferences(owner)
    return usage_today(tuple(lines), now=now, allowance_eur=preferences.account_daily_eur)
