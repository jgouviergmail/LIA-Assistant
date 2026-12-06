"""Explicit owner assistance reuses News's durable admission and immutable single-call plan."""

import asyncio
import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import NEWS_AI_POLICY
from src.core.exceptions import BaseAPIException
from src.core.llm_config_helper import get_llm_config_for_agent, resolve_context_window_for_slot
from src.domains.news.admission import NewsAdmission
from src.domains.news.ai.eligibility import require_assist_evidence
from src.domains.news.ai.evidence import manual_evidence
from src.domains.news.ai.planning import assist_slot, plan_assist
from src.domains.news.ai.requests import NewsAssistCommand
from src.domains.news.ai.schemas import NewsAssistKind, NewsAssistSnapshot, NewsWebContext
from src.domains.news.ai.web_context import NewsWebReading, file_web_reading, read_web_context
from src.domains.news.budget import lock_news_spend
from src.domains.news.consultations import news_run_id, news_search_run_id
from src.domains.news.errors import NewsError, refuse
from src.domains.news.events import arm_news_changed
from src.domains.news.factcheck.research import (
    NewsFactReading,
    file_fact_research,
    research_claims,
)
from src.domains.news.factcheck.schemas import NewsClaimsResult, NewsFactInputs
from src.domains.news.job_models import NewsJob, NewsJobCall
from src.domains.news.job_state import (
    NewsCallPlan,
    NewsJobReceipt,
    NewsJobRequest,
    NewsJobState,
    NewsOperation,
    NewsWorkClass,
)
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.news.translation.schemas import NewsReadContext
from src.domains.news.work_policy import enforce_work
from src.infrastructure.database.session import get_db_context


def _request(context: NewsReadContext, command: NewsAssistCommand) -> NewsJobRequest:
    meaning = command.model_dump_json(exclude={"command_id"})
    identity = f"{context.owner}:{context.language}:{NEWS_AI_POLICY}:{meaning}"
    return NewsJobRequest(
        command_id=command.command_id,
        operation=NewsOperation(command.action.value),
        identity=hashlib.sha256(identity.encode()).hexdigest(),
        work_class=NewsWorkClass.INTERACTIVE,
        replaces_job_id=command.replacement.job_id if command.replacement is not None else None,
    )


def _matches_request(
    snapshot: NewsAssistSnapshot | None, context: NewsReadContext, command: NewsAssistCommand
) -> bool:
    """A retry preserves action, exact evidence, words, locale and requested scope."""
    if snapshot is None:
        return False
    return (
        snapshot.action == command.action
        and tuple(article.ref for article in snapshot.evidence.documents) == command.refs
        and snapshot.question == command.question
        and snapshot.evidence.language == context.language
        and (command.scope == "preview")
        == all(article.scope == "preview" for article in snapshot.evidence.documents)
        and (snapshot.fact.claims_job if snapshot.fact else None) == command.claims_job_id
    )


async def _claims_to_check(
    db: AsyncSession, context: NewsReadContext, command: NewsAssistCommand
) -> NewsClaimsResult:
    """The first act a fact-check verifies the claims of, for this very article.

    Its claims, as it admitted them, and what it flagged beside them (2026-12-05).

    Args:
        db: The caller's short read transaction.
        context: The reader and their language.
        command: The second act's command; it names the first act.

    Returns:
        The first act's result: the admitted claims in their order, and its signals.

    Raises:
        BaseAPIException: The first act is not this person's, did not succeed, read another
            article or another language, or found no claim: there is nothing to verify.
    """
    if command.claims_job_id is None:
        refuse(NewsError.CONFLICT, 409)
    jobs = NewsJobsRepository(db)
    first = await jobs.owned(context.owner, command.claims_job_id)
    plan = await jobs.read_plan(context.owner, first.id)
    listed = plan.units[0].assist if plan.units else None
    if (
        first.state != NewsJobState.SUCCEEDED
        or listed is None
        or listed.action != NewsAssistKind.CLAIMS
        or tuple(article.ref for article in listed.evidence.documents) != command.refs
        or listed.evidence.language != context.language
    ):
        refuse(NewsError.CONFLICT, 409)
    values = await jobs.read_results(context.owner, first.id)
    if not values or values[0] is None:
        refuse(NewsError.CONFLICT, 409)
    result = NewsClaimsResult.model_validate_json(values[0])
    if not result.claims:
        refuse(NewsError.CONFLICT, 409)
    return result


async def _retry(db: AsyncSession, context: NewsReadContext, command: NewsAssistCommand) -> None:
    """A new attempt names the same act; unknown work needs the explicit extra-cost acknowledgement."""
    previous_id = command.retry_job_id or (
        command.replacement.job_id if command.replacement else None
    )
    if previous_id is None:
        return
    jobs = NewsJobsRepository(db)
    previous = await jobs.owned(context.owner, previous_id)
    plan = await jobs.read_plan(context.owner, previous.id)
    snapshot = plan.units[0].assist if plan.units else None
    if not _matches_request(snapshot, context, command):
        refuse(NewsError.CONFLICT, 409)
    if command.replacement is not None:
        if previous.state != NewsJobState.UNCERTAIN:
            refuse(NewsError.CONFLICT, 409)
    elif previous.state not in (NewsJobState.FAILED, NewsJobState.CANCELLED) or await db.scalar(
        select(exists().where(NewsJobCall.job_id == previous.id, NewsJobCall.settled_at.is_(None)))
    ):
        refuse(NewsError.BUSY, 409)


async def build_assist_plan(snapshot: NewsAssistSnapshot) -> NewsCallPlan:
    """CPU work runs off-loop and outside every SQL transaction; no provider is contacted."""
    slot = assist_slot(snapshot.action)
    config = get_llm_config_for_agent(settings, slot)
    try:
        return await asyncio.to_thread(
            plan_assist,
            snapshot,
            config=config,
            context_tokens=resolve_context_window_for_slot(slot, snapshot=config).tokens,
        )
    except ValueError:
        refuse(NewsError.PLAN_TOO_LARGE, 422)


def _without_pages(snapshot: NewsAssistSnapshot) -> NewsAssistSnapshot | None:
    """The same act with its searched pages set aside, and said so; None when it carries none."""
    web = snapshot.web
    if web is None or not web.sources:
        return None
    omitted = NewsWebContext(
        status="omitted",
        provider=web.provider,
        query=web.query,
        queries=web.queries,
        searched_at=web.searched_at,
    )
    return snapshot.model_copy(update={"web": omitted})


async def _plan_explained(snapshot: NewsAssistSnapshot) -> NewsCallPlan:
    """Plan an act; a search's pages never make an act that fits without them fail.

    Args:
        snapshot: The act's evidence, with the pages a search found for an explanation.

    Returns:
        The plan, written from the article alone when the pages do not fit beside it.

    Raises:
        BaseAPIException: The act does not fit its published bound even without pages.
    """
    try:
        return await build_assist_plan(snapshot)
    except BaseAPIException:
        lighter = _without_pages(snapshot)
        if lighter is None:
            raise
    return await build_assist_plan(lighter)


@dataclass(frozen=True, slots=True)
class _Outside:
    """An act's inputs once it read the public web, and what that reading must file.

    Attributes:
        snapshot: The act's inputs, with what the web returned for it.
        searched: An explanation's search, to file; none for another act.
        researched: A fact-check's research, to file; none for another act.
    """

    snapshot: NewsAssistSnapshot
    searched: NewsWebReading | None = None
    researched: NewsFactReading | None = None


async def _read_outside(
    snapshot: NewsAssistSnapshot,
    context: NewsReadContext,
    command: NewsAssistCommand,
    listed: NewsClaimsResult | None,
) -> _Outside:
    """Read what an act needs of the public web, under no database session. Never raises.

    Args:
        snapshot: The act's owned evidence.
        context: The reader and their language.
        command: The act asked.
        listed: The first act a fact-check verifies the claims of; none for every other act.

    Returns:
        The inputs completed: an explanation's pages, a fact-check's claims and research.
    """
    if command.action == NewsAssistKind.EXPLAIN:
        searched = await read_web_context(snapshot, owner=context.owner, language=context.language)
        return _Outside(snapshot.model_copy(update={"web": searched.context}), searched=searched)
    if listed is not None and listed.claims and command.claims_job_id is not None:
        researched = await research_claims(
            listed.claims,
            owner=context.owner,
            language=context.language,
            first_number=len(snapshot.evidence.documents) + 1,
        )
        fact = NewsFactInputs(
            claims_job=command.claims_job_id,
            claims=listed.claims,
            research=researched.research,
            signals=listed.signals,
            signals_cut=listed.signals_cut,
        )
        return _Outside(snapshot.model_copy(update={"fact": fact}), researched=researched)
    return _Outside(snapshot)


async def request_news_assist(
    context: NewsReadContext, command: NewsAssistCommand
) -> NewsJobReceipt:
    """Authorize before replay, prepare once, and revalidate under the shared account spend fence."""
    request = _request(context, command)
    async with get_db_context() as db:
        snapshot = await manual_evidence(db, context, command)
        await require_assist_evidence(db, context.owner, snapshot, automatic=False)
        jobs = NewsJobsRepository(db)
        replay = await jobs.existing_command(context.owner, request)
        if replay is not None:
            return await jobs.receipt(replay)
        await enforce_work(db, context.owner, request.operation, request.work_class)
        await _retry(db, context, command)
        canonical = await db.scalar(
            select(NewsJob).where(
                NewsJob.user_id == context.owner,
                NewsJob.operation == request.operation,
                NewsJob.operation_key == request.identity,
                NewsJob.canonical_id.is_(None),
            )
        )
        previous = await jobs.read_plan(context.owner, canonical.id) if canonical else None
        listed = (
            await _claims_to_check(db, context, command)
            if previous is None and command.action == NewsAssistKind.FACT_CHECK
            else None
        )
    # What an act reads of the public web is read ONCE, when its plan is first built: here,
    # between the two sessions (ADR-304), and frozen with the plan — a canonical act already
    # planned is read again as it was.
    outside = (
        await _read_outside(snapshot, context, command, listed)
        if previous is None
        else _Outside(snapshot)
    )
    snapshot = outside.snapshot
    receipt: NewsJobReceipt | None = None
    try:
        plan = previous or await _plan_explained(snapshot)
        async with get_db_context() as db:
            await lock_news_spend(db, context.owner)
            await require_assist_evidence(db, context.owner, snapshot, automatic=False)
            replay = await NewsJobsRepository(db).existing_command(context.owner, request)
            if replay is not None:
                receipt = await NewsJobsRepository(db).receipt(replay)
                return receipt
            await _retry(db, context, command)
            receipt = await NewsAdmission(db).admit_plan(
                context.owner, request, plan, now=datetime.now(UTC)
            )
            arm_news_changed(db, context.owner)
            return receipt
    finally:
        # The search happened whatever the admission answered: it is filed under the act's
        # run where one exists, under the command's own otherwise.
        run_id = (
            news_run_id(receipt.job_id)
            if receipt is not None
            else news_search_run_id(command.command_id)
        )
        if outside.searched is not None:
            await file_web_reading(outside.searched, owner=context.owner, run_id=run_id)
        if outside.researched is not None:
            await file_fact_research(outside.researched, owner=context.owner, run_id=run_id)
