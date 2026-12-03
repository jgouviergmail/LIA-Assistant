"""News collection and maintenance composition; housekeeping never needs collection consent."""

from datetime import UTC, datetime

import structlog
from sqlalchemy import func, select

from src.core.config import settings
from src.domains.news.ai.automatic import prepare_news_assists
from src.domains.news.cadence import take_due_accounts
from src.domains.news.collection import collect_due_news
from src.domains.news.events import news_hints_per_pass
from src.domains.news.job_lifecycle import (
    expire_job_content,
    purge_closed_calls,
    purge_job_tombstones,
    release_unsent_orphans,
)
from src.domains.news.job_models import NewsJobCall
from src.domains.news.job_state import NewsCallState
from src.domains.news.labels.automatic import label_news_articles
from src.domains.news.lifecycle import (
    expire_articles,
    expire_personal_views,
    purge_source_commands,
    purge_tombstones,
)
from src.domains.news.translation.automatic import (
    prepare_arrived_originals,
    prepare_news_metadata,
)
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.metrics_news import news_outstanding_calls, news_reserved_eur
from src.infrastructure.scheduler.news_accounting import reconcile_received_news
from src.infrastructure.scheduler.news_decisions import file_label_run, recover_news_decisions
from src.infrastructure.scheduler.news_runs import recover_news_publications

logger = structlog.get_logger(__name__)


async def run_news_collection() -> None:
    """One leader starts a pass; claims still protect against overlapping leaders/workers.

    Each stage tells an account's open pages once what it changed (`news_hints_per_pass`),
    never once per article it committed: what arrived is told when the arrival ends, before
    a slow decision provider labels it. Labelling already tells each account once, when that
    account is done: gathered with the others', its hint would wait for their provider calls.
    """
    now = datetime.now(UTC)
    async with get_db_context() as db:
        owners = await take_due_accounts(db, now=now, limit=settings.news_collection_batch)
    async with news_hints_per_pass():
        report = await collect_due_news(now=now, automatic_owners=owners)
        # What arrived in its reader's language needs no model: it is shown now, whatever
        # the account's sweep period, and a reader who just gained articles has them judged.
        arrived = await prepare_arrived_originals(now=now, sources=report.sources)
    async with news_hints_per_pass():
        await prepare_news_metadata(now=now, owners=owners)
        await prepare_news_assists(now=now, owners=owners)
    # Last: a slow decision provider delays nothing that came before.
    await label_news_articles(
        now=now,
        owners=(*owners, *(owner for owner in arrived if owner not in owners)),
        file_run=file_label_run,
    )
    logger.info(
        "news_collection_pass", attempted_count=report.attempted, settled_count=report.settled
    )


async def run_news_maintenance() -> None:
    """Recover received facts first, then bounded SQL-only cleanup and exact debt gauges.

    The whole pass tells each account it changed once, when its last step ends.
    """
    async with news_hints_per_pass():
        await reconcile_received_news()
        await recover_news_publications()
        await recover_news_decisions()
        now = datetime.now(UTC)
        for operation in (
            expire_personal_views,
            expire_articles,
            purge_tombstones,
            purge_source_commands,
            expire_job_content,
            purge_job_tombstones,
            release_unsent_orphans,
            purge_closed_calls,
        ):
            async with get_db_context() as db:
                await operation(db, now=now)
    async with get_db_context() as db:
        rows = (
            await db.execute(
                select(NewsJobCall.state, func.count(), func.sum(NewsJobCall.reserved_eur))
                .where(NewsJobCall.settled_at.is_(None))
                .group_by(NewsJobCall.state)
            )
        ).all()
    counts = {row[0]: row[1] for row in rows}
    for state in (
        NewsCallState.RESERVED,
        NewsCallState.DISPATCHED,
        NewsCallState.RECEIVED,
        NewsCallState.UNKNOWN,
    ):
        news_outstanding_calls.labels(state=state.value).set(counts.get(state, 0))
    news_reserved_eur.set(float(sum(row[2] for row in rows)))
