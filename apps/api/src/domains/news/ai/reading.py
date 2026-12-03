"""Passive owned AI result projection; records never grant withdrawn source authority."""

from typing import TypedDict
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.news.ai.eligibility import assist_evidence_is_current
from src.domains.news.ai.requests import NewsAssistView
from src.domains.news.ai.schemas import FACT_ASSISTS, NewsAIAnswer, NewsAssistKind
from src.domains.news.errors import NewsError, refuse
from src.domains.news.factcheck.schemas import (
    NewsClaimsResult,
    NewsFactCheckResult,
    fact_sources_of,
)
from src.domains.news.job_state import NewsJobState, NewsWorkClass
from src.domains.news.job_view import read_job_view
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.news.translation.schemas import NewsReadContext


async def read_assist(db: AsyncSession, context: NewsReadContext, identity: UUID) -> NewsAssistView:
    """Never regenerate, reserve or reveal another account's saved assistance."""
    jobs = NewsJobsRepository(db)
    job = await jobs.owned(context.owner, identity)
    plan = await jobs.read_plan(context.owner, job.id)
    snapshot = plan.units[0].assist if plan.units else None
    if snapshot is None:
        refuse(NewsError.NOT_FOUND, 404)
    if snapshot.evidence.language != context.language:
        refuse(NewsError.CONFLICT, 409)
    stale = not await assist_evidence_is_current(
        db, context.owner, snapshot, automatic=job.work_class != NewsWorkClass.INTERACTIVE
    )
    values = await jobs.read_results(context.owner, job.id)
    stored = (
        values[0]
        if (not stale and job.state == NewsJobState.SUCCEEDED and values and values[0] is not None)
        else None
    )
    shown = None if stale else snapshot
    return NewsAssistView(
        job=await read_job_view(db, context.owner, job.id),
        action=snapshot.action,
        language=snapshot.evidence.language,
        stale=stale,
        covered_articles=len(snapshot.evidence.documents),
        total_articles=snapshot.evidence.total,
        sources=shown.evidence.documents if shown else (),
        web=shown.web if shown else None,
        fact=shown.fact if shown else None,
        fact_sources=fact_sources_of(shown.fact) if shown and shown.fact else (),
        created_at=job.created_at,
        **_written(snapshot.action, stored),
    )


class _Written(TypedDict):
    """The three result fields of a view; a shown result fills exactly one."""

    answer: NewsAIAnswer | None
    claims: NewsClaimsResult | None
    fact_check: NewsFactCheckResult | None


def _written(action: NewsAssistKind, stored: str | None) -> _Written:
    """What an act stored, under the field its kind is read in.

    Each act stores what the code admitted of its own answer: a fact-check's two acts write
    their claims and their verdicts, every other act the common answer.

    Args:
        action: The act read.
        stored: Its stored result; None while it has none to show.

    Returns:
        The view's three result fields, exactly one of them filled when a result is shown.
    """
    return {
        "answer": (
            NewsAIAnswer.model_validate_json(stored)
            if stored is not None and action not in FACT_ASSISTS
            else None
        ),
        "claims": (
            NewsClaimsResult.model_validate_json(stored)
            if stored is not None and action == NewsAssistKind.CLAIMS
            else None
        ),
        "fact_check": (
            NewsFactCheckResult.model_validate_json(stored)
            if stored is not None and action == NewsAssistKind.FACT_CHECK
            else None
        ),
    }
