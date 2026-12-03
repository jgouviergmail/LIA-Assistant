"""Recoverable once-only decision filing from durable News work and publication outcomes."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import String, cast, exists, func, select

from src.core.constants import NEWS_DB_BATCH_ROWS
from src.domains.agents.effects.decision_recorder import record_decision_once
from src.domains.agents.effects.decisions import out_of_turn_decision
from src.domains.agents.effects.models import AgentDecision, DecisionOutcome
from src.domains.news.consultations import (
    NEWS_ARTICLE_SECTION,
    NEWS_RUN_PREFIX,
    NEWS_SCHEDULED_SURFACE,
    news_run_id,
)
from src.domains.news.job_models import NewsJob, NewsJobCall
from src.domains.news.job_state import NewsCallState, NewsJobState, NewsWorkClass
from src.domains.news.translation.models import NewsTranslation
from src.domains.news.translation.schemas import TranslationState
from src.domains.shared.consultation_sink import consultation_collector
from src.domains.shared.consultation_surfaces import record_surface_consultations
from src.infrastructure.database.session import get_db_context

_TERMINAL = (
    NewsJobState.SUCCEEDED,
    NewsJobState.FAILED,
    NewsJobState.CANCELLED,
    NewsJobState.UNCERTAIN,
)


async def file_news_decision(identity: UUID) -> None:
    """File after publication settles; an unsent local refusal is not a model act."""
    async with get_db_context() as db:
        job = await db.get(NewsJob, identity)
        if job is None or job.state not in _TERMINAL:
            return
        first = await db.scalar(
            select(func.min(NewsJobCall.dispatched_at)).where(
                NewsJobCall.job_id == identity,
                NewsJobCall.state.in_(
                    (NewsCallState.APPLIED, NewsCallState.RECEIVED, NewsCallState.UNKNOWN)
                ),
            )
        )
        if first is None:
            return
        published = await db.scalar(
            select(NewsTranslation.state).where(NewsTranslation.job_id == identity)
        )
        if job.state == NewsJobState.SUCCEEDED and published == TranslationState.WAITING:
            return
        run_id = news_run_id(job.id)
        decision = out_of_turn_decision(
            run_id=run_id,
            user_id=job.user_id,
            thread_id=run_id,
            source="user" if job.work_class == NewsWorkClass.INTERACTIVE else "scheduled",
        )
        decision.route = "news"
        decision.started_at, decision.ended_at = first, job.updated_at
        if job.state == NewsJobState.SUCCEEDED and published in (None, TranslationState.READY):
            decision.outcome = DecisionOutcome.ANSWERED
        elif job.state == NewsJobState.FAILED or published in (
            TranslationState.REFUSED,
            TranslationState.STALE,
        ):
            decision.outcome = DecisionOutcome.FAILED
    await record_decision_once(decision)


async def file_label_run(owner: UUID, run_id: str, started_at: datetime, labelled: bool) -> None:
    """File one account's labelling pass, once: the run its decision requests were billed under.

    A pass gives a model each article's words to judge, so its run reads the articles, like
    the automatic translation of one: the consultation register says so, under the same run
    and on the same condition (something was billed), so the two registers never disagree.

    Args:
        owner: The account the articles were judged for.
        run_id: The pass's run (`news_labels_run_id`).
        started_at: When the account's pass began.
        labelled: Whether at least one article was filed under its categories.
    """
    ended_at = datetime.now(UTC)
    decision = out_of_turn_decision(
        run_id=run_id, user_id=owner, thread_id=run_id, source="scheduled"
    )
    decision.route = "news_labels"
    decision.started_at, decision.ended_at = started_at, ended_at
    decision.outcome = DecisionOutcome.ANSWERED if labelled else DecisionOutcome.FAILED
    try:
        async with consultation_collector(run_id):
            record_surface_consultations(
                surface=NEWS_SCHEDULED_SURFACE,
                user_id=owner,
                run_id=run_id,
                opened=(NEWS_ARTICLE_SECTION,),
                duration_ms=int((ended_at - started_at).total_seconds() * 1000),
            )
    finally:
        # The run's spine: a cancellation reaching the read's write never costs the act.
        await record_decision_once(decision)


async def recover_news_decisions() -> None:
    """A failed register write remains discoverable; no optimistic filed flag hides it."""
    async with get_db_context() as db:
        identities = tuple(
            (
                await db.scalars(
                    select(NewsJob.id)
                    .where(
                        NewsJob.state.in_(_TERMINAL),
                        NewsJob.canonical_id.is_(None),
                        ~exists().where(
                            AgentDecision.run_id == NEWS_RUN_PREFIX + cast(NewsJob.id, String)
                        ),
                        exists().where(
                            NewsJobCall.job_id == NewsJob.id,
                            NewsJobCall.state.in_(
                                (
                                    NewsCallState.APPLIED,
                                    NewsCallState.RECEIVED,
                                    NewsCallState.UNKNOWN,
                                )
                            ),
                        ),
                    )
                    .order_by(NewsJob.updated_at, NewsJob.id)
                    .limit(NEWS_DB_BATCH_ROWS)
                )
            ).all()
        )
    for identity in identities:
        await file_news_decision(identity)
