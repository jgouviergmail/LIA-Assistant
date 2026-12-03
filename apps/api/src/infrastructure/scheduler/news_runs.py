"""Compose fair durable News units with their native model, publication and register doors."""

import asyncio
from datetime import UTC, datetime
from uuid import UUID

import structlog
from sqlalchemy import select

from src.core.config import settings
from src.core.constants import NEWS_DB_BATCH_ROWS
from src.domains.news.events import news_hints_per_pass
from src.domains.news.job_lifecycle import close_lost_dispatches
from src.domains.news.job_models import NewsJob
from src.domains.news.job_state import NewsJobClaim, NewsJobState
from src.domains.news.runner import run_news_unit
from src.domains.news.scheduling import claim_due_jobs
from src.domains.news.translation.models import NewsTranslation
from src.domains.news.translation.publication import publish_translation
from src.domains.news.translation.schemas import TranslationState
from src.infrastructure.database.session import get_db_context
from src.infrastructure.scheduler.news_accounting import reconcile_news_call
from src.infrastructure.scheduler.news_decisions import file_news_decision
from src.infrastructure.scheduler.news_model import invoke_news_model

logger = structlog.get_logger(__name__)


async def serve_news_claim(claim: NewsJobClaim) -> None:
    """A failed account never cancels another account; cancellation still closes its own debt.

    A claim tells its account once, when it ends (its settlement and its publication are two
    commits), and never waits for another account's claim to do so. Its decision is filed
    whatever it ended on; a register that cannot be written is logged and filed again by
    ``recover_news_decisions``, never raised over another account's claim or a cancellation.
    """
    async with news_hints_per_pass():
        try:
            await run_news_unit(
                claim,
                invoke=invoke_news_model,
                reconcile=reconcile_news_call,
                now=datetime.now(UTC),
            )
            await publish_translation(claim.user_id, claim.job_id)
        except Exception:
            logger.exception("news_unit_failed", job_id=str(claim.job_id))
        finally:
            await _file_decision(claim.job_id)


async def _file_decision(identity: UUID) -> None:
    """File one ended job's decision; a register that cannot be written is logged, never raised.

    ``recover_news_decisions`` files it again on a later pass. Raised here, it would end the
    pass over other accounts' work, or replace the cancellation an ending claim carries.
    """
    try:
        await file_news_decision(identity)
    except Exception:
        logger.exception("news_decision_filing_failed", job_id=str(identity))


async def close_lost_news_calls() -> None:
    """Close what a killed executor left dispatched, then publish and file what that ends.

    A call past the deadline it declared is said unknown and its job uncertain: the account,
    and the instance's concurrency, are given back before this pass claims anything. The
    job's translation, if it has one, is told at once, and its decision is filed.
    """
    async with news_hints_per_pass():
        async with get_db_context() as db:
            closed = await close_lost_dispatches(db, now=datetime.now(UTC))
        for owner, identity in closed:
            try:
                await publish_translation(owner, identity)
            except Exception:
                logger.exception("news_lost_publication_failed", job_id=str(identity))
            finally:
                await _file_decision(identity)


async def run_news_jobs() -> None:
    """One claim per account; commit every claim before opening any provider connection."""
    try:
        await close_lost_news_calls()
    except Exception:
        # The sweep never costs the pass its claims; the next one tries again.
        logger.exception("news_lost_dispatch_sweep_failed")
    async with get_db_context() as db:
        claims = await claim_due_jobs(
            db, now=datetime.now(UTC), limit=settings.news_llm_concurrency
        )
    await asyncio.gather(*(serve_news_claim(claim) for claim in claims))


async def recover_news_publications() -> None:
    """A crash after final billing cannot strand a complete, paid translation."""
    async with get_db_context() as db:
        rows = (
            await db.execute(
                select(NewsTranslation.user_id, NewsTranslation.job_id)
                .join(NewsJob, NewsJob.id == NewsTranslation.job_id)
                .where(
                    NewsTranslation.state == TranslationState.WAITING,
                    NewsJob.state.in_(
                        (
                            NewsJobState.SUCCEEDED,
                            NewsJobState.FAILED,
                            NewsJobState.CANCELLED,
                            NewsJobState.UNCERTAIN,
                        )
                    ),
                )
                .order_by(NewsTranslation.created_at, NewsTranslation.id)
                .limit(NEWS_DB_BATCH_ROWS)
            )
        ).all()
    for owner, identity in rows:
        try:
            await publish_translation(owner, identity)
        except Exception:
            logger.exception("news_publication_recovery_failed", job_id=str(identity))
