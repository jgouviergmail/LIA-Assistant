"""Passive owned financial projection, read from the same immutable native billing receipts."""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.chat.batch_models import UsagePersistenceBatch
from src.domains.chat.tracking_batch import UsageBatch
from src.domains.news.api_schemas import NewsJobView, NewsUsageView
from src.domains.news.job_models import NewsJobCall
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.users.active_reader import require_active_owner_read


async def read_job_view(db: AsyncSession, owner: UUID, identity: UUID) -> NewsJobView:
    """Retain the full open hold even when a partial invoice is already paid; never sum the two as spend."""
    await require_active_owner_read(db, owner)
    repository = NewsJobsRepository(db)
    job = await repository.owned(owner, identity)
    receipt = await repository.receipt(job)
    rows = (
        await db.execute(
            select(NewsJobCall, UsagePersistenceBatch)
            .outerjoin(
                UsagePersistenceBatch,
                (UsagePersistenceBatch.id == NewsJobCall.native_batch_id)
                & (UsagePersistenceBatch.user_id == owner),
            )
            .where(NewsJobCall.job_id == receipt.job_id, NewsJobCall.user_id == owner)
        )
    ).all()
    reported, billed = Decimal(0), Decimal(0)
    inputs = outputs = cache_reads = cache_writes = 0
    for _, native in rows:
        if native is None:
            continue
        batch = UsageBatch.model_validate_json(native.envelope)
        for node in batch.nodes:
            amount = Decimal(str(node.cost_eur))
            reported += amount
            billed += amount if native.applied_at is not None else Decimal(0)
            inputs += node.prompt_tokens
            outputs += node.completion_tokens
            cache_reads += node.cached_tokens
            cache_writes += node.cache_write_tokens
    return NewsJobView(
        job_id=receipt.job_id,
        replaces_job_id=job.replaces_job_id,
        state=receipt.state,
        call_ids=receipt.call_ids,
        reserved_eur=receipt.reserved_eur,
        usage=NewsUsageView(
            reported_eur=reported,
            billed_eur=billed,
            input_tokens=inputs,
            output_tokens=outputs,
            cache_read_tokens=cache_reads,
            cache_write_tokens=cache_writes,
            final=all(call.settled_at is not None for call, _ in rows),
        ),
    )
