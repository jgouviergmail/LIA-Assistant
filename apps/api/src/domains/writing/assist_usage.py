"""Project the existing account ledger into a private document's assist history."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import String, and_, cast, func, literal, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from src.core.constants import WRITING_ASSIST_RUN_PREFIX, WRITING_PAGE_SIZE
from src.domains.chat.models import MessageTokenSummary
from src.domains.writing.assist_jobs import assist_receipt
from src.domains.writing.assist_schemas import AssistAmounts, AssistUsageItem, AssistUsagePage
from src.domains.writing.models import WritingAssistJob
from src.domains.writing.repository import WritingRepository


def _usage_item(
    job: WritingAssistJob, tokens: int | None, cost: Decimal | None, now: datetime
) -> AssistUsageItem:
    usage = (
        AssistAmounts(tokens=tokens, cost_eur=cost)
        if tokens is not None and cost is not None
        else None
    )
    # Validated, not constructed: the stored kind is a string the schema holds to its vocabulary.
    return AssistUsageItem.model_validate(
        {
            **assist_receipt(job, now).model_dump(),
            "kind": job.kind,
            "created_at": job.created_at,
            "usage": usage,
            "accounting_pending": job.finished_at is None and job.deadline_at > now,
        }
    )


async def read_assist_usage(
    db: AsyncSession, owner: UUID, document: UUID, *, offset: int
) -> AssistUsagePage:
    """Read a page and the document total at the same database snapshot."""
    await WritingRepository(db).owned(owner, document)
    now = datetime.now(UTC)
    job, meter = WritingAssistJob, MessageTokenSummary
    run_id = literal(WRITING_ASSIST_RUN_PREFIX) + func.replace(cast(job.id, String), "-", "")
    ledger = (
        select(
            job,
            meter.id.label("meter_id"),
            (meter.total_prompt_tokens + meter.total_completion_tokens).label("tokens"),
            meter.billed_cost_sql().label("cost"),
        )
        .outerjoin(meter, and_(meter.run_id == run_id, meter.user_id == job.user_id))
        .where(job.user_id == owner, job.document_id == document)
        .cte()
    )
    totals = (
        select(
            func.count().label("total"),
            func.count(ledger.c.meter_id).label("measured"),
            func.count()
            .filter(ledger.c.finished_at.is_(None), ledger.c.deadline_at > now)
            .label("pending"),
            func.coalesce(func.sum(ledger.c.tokens), 0).label("all_tokens"),
            func.coalesce(func.sum(ledger.c.cost), Decimal(0)).label("all_cost"),
        )
        .select_from(ledger)
        .cte()
    )
    page = (
        select(ledger)
        .order_by(ledger.c.created_at.desc(), ledger.c.id.desc())
        .offset(offset)
        .limit(WRITING_PAGE_SIZE)
        .subquery()
    )
    statement = (
        select(aliased(job, page), page.c.tokens, page.c.cost, totals)
        .select_from(totals.outerjoin(page, true()))
        .order_by(page.c.created_at.desc(), page.c.id.desc())
    )
    rows = (await db.execute(statement)).all()
    return AssistUsagePage(
        items=[
            _usage_item(row[0], row.tokens, row.cost, now) for row in rows if row[0] is not None
        ],
        total=rows[0].total,
        measured=rows[0].measured,
        pending=rows[0].pending,
        page_size=WRITING_PAGE_SIZE,
        totals=AssistAmounts(tokens=rows[0].all_tokens, cost_eur=rows[0].all_cost),
    )
