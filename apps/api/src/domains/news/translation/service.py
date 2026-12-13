"""Prepare and reuse whole translations; all GET projections remain strictly passive."""

import asyncio
import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import NEWS_TRANSLATION_POLICY, NEWS_TRANSLATION_SLOT
from src.core.llm_config_helper import get_llm_config_for_agent, resolve_context_window_for_slot
from src.core.security.utils import decrypt_data
from src.domains.news.admission import NewsAdmission
from src.domains.news.budget import lock_news_spend
from src.domains.news.errors import NewsError, refuse
from src.domains.news.events import arm_news_changed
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
from src.domains.news.schemas import NewsStoredContent
from src.domains.news.translation.body import acquire_body
from src.domains.news.translation.eligibility import require_translation_evidence
from src.domains.news.translation.evidence import read_source, source_blocks
from src.domains.news.translation.language import LanguagePartition, partition_language
from src.domains.news.translation.models import NewsTranslation
from src.domains.news.translation.planning import plan_translation
from src.domains.news.translation.publication import publish_translation
from src.domains.news.translation.retry_policy import offered_again
from src.domains.news.translation.schemas import (
    NewsContentRef,
    NewsLocaleView,
    NewsReadContext,
    TranslationPart,
    TranslationPublication,
    TranslationState,
)
from src.domains.news.work_policy import work_allowed
from src.infrastructure.database.session import get_db_context


async def find_translation(
    db: AsyncSession,
    context: NewsReadContext,
    ref: NewsContentRef,
    part: TranslationPart,
) -> NewsTranslation | None:
    """Query one owner's exact immutable reference; caller authorizes the evidence first."""
    row: NewsTranslation | None = await db.scalar(
        select(NewsTranslation).where(
            NewsTranslation.user_id == context.owner,
            NewsTranslation.revision_id == ref.revision_id,
            NewsTranslation.saved_id == ref.saved_id,
            NewsTranslation.language == context.language,
            NewsTranslation.part == part,
            NewsTranslation.policy == NEWS_TRANSLATION_POLICY,
        )
    )
    return row


async def read_translation(
    context: NewsReadContext,
    ref: NewsContentRef,
    *,
    part: TranslationPart,
) -> NewsLocaleView | None:
    """Read an authorized complete translation, or absence; no model, fetch or write."""
    async with get_db_context() as db:
        await read_source(db, context, ref)
        row = await find_translation(db, context, ref, part)
        return (
            NewsLocaleView.model_validate_json(decrypt_data(row.view_encrypted))
            if row is not None and row.view_encrypted is not None
            else None
        )


@dataclass(frozen=True, slots=True)
class _Preparation:
    """Detached authority and immutable inputs, held across planning without a session.

    ``fresh`` is a new act on the same projection: the person's explicit retry, or the
    automatic pass offering a refused one again once due (`retry_policy`).
    """

    request: NewsJobRequest
    publication: TranslationPublication
    previous: NewsCallPlan | None
    existing_job: UUID | None
    replay: NewsJobReceipt | None
    fresh: bool


async def _is_fresh(
    db: AsyncSession,
    existing: NewsTranslation | None,
    work_class: NewsWorkClass,
    retry_refused: bool,
) -> bool:
    """A new act on the projection: the person's retry, or automatic work meeting a due refusal."""
    if retry_refused:
        return True
    if work_class == NewsWorkClass.INTERACTIVE or existing is None:
        return False
    return await _offered_again(db, existing.id)


async def _offered_again(db: AsyncSession, identity: UUID) -> bool:
    """Whether the automatic pass may offer this refused projection now."""
    return bool(
        await db.scalar(
            select(
                exists().where(
                    NewsTranslation.id == identity,
                    offered_again(
                        NewsTranslation.state,
                        NewsTranslation.retry_at,
                        NewsTranslation.rules_version,
                        now=datetime.now(UTC),
                    ),
                )
            )
        )
    )


async def _require_retryable(db: AsyncSession, job: NewsJob | None, replaces: UUID | None) -> None:
    """A retry needs settlement; an acknowledged new act names its exact uncertain predecessor."""
    if replaces is not None:
        if job is None or job.id != replaces or job.state != NewsJobState.UNCERTAIN:
            refuse(NewsError.CONFLICT, 409)
        return
    if job is None:
        return
    if job.state not in (NewsJobState.SUCCEEDED, NewsJobState.FAILED, NewsJobState.CANCELLED):
        refuse(NewsError.BUSY, 409)
    if await db.scalar(
        select(exists().where(NewsJobCall.job_id == job.id, NewsJobCall.settled_at.is_(None)))
    ):
        refuse(NewsError.BUSY, 409)


async def known_body(
    db: AsyncSession, context: NewsReadContext, ref: NewsContentRef, fallback: NewsStoredContent
) -> NewsStoredContent:
    """Reuse a previously acquired immutable body in another locale without fetching its URL again."""
    sealed = await db.scalar(
        select(NewsJob.plan_encrypted)
        .join(
            NewsTranslation,
            NewsTranslation.job_id == NewsJob.id,
        )
        .where(
            NewsTranslation.user_id == context.owner,
            NewsTranslation.revision_id == ref.revision_id,
            NewsTranslation.saved_id == ref.saved_id,
            NewsTranslation.part == TranslationPart.BODY,
        )
        .order_by(NewsTranslation.created_at, NewsTranslation.id)
        .limit(1)
    )
    if sealed is None:
        return fallback
    publication = NewsCallPlan.model_validate_json(decrypt_data(sealed)).publication
    return publication.source if publication is not None else fallback


def _request(
    context: NewsReadContext,
    ref: NewsContentRef,
    part: TranslationPart,
    command_id: UUID,
    work_class: NewsWorkClass,
    job: NewsJob | None,
    retry_refused: bool,
    replaces: UUID | None,
) -> NewsJobRequest:
    """An explicit retry has a fresh logical identity; ordinary readers join the winning one."""
    identity = hashlib.sha256(
        f"{context.owner}:{ref.model_dump_json()}:{context.language}:{part}:{NEWS_TRANSLATION_POLICY}".encode()
    ).hexdigest()
    if replaces is not None:
        identity = hashlib.sha256(
            f"{identity}:replacement:{replaces}:{command_id}".encode()
        ).hexdigest()
    elif retry_refused:
        identity = hashlib.sha256(f"{identity}:retry:{command_id}".encode()).hexdigest()
    elif job is not None:
        identity = job.operation_key
    return NewsJobRequest(
        command_id=command_id,
        identity=identity,
        work_class=work_class,
        replaces_job_id=replaces,
        operation=(
            NewsOperation.TRANSLATE_METADATA
            if part == TranslationPart.METADATA
            else NewsOperation.TRANSLATE_BODY
        ),
    )


async def _prepare(
    context: NewsReadContext,
    ref: NewsContentRef,
    part: TranslationPart,
    command_id: UUID,
    work_class: NewsWorkClass,
    retry_refused: bool,
    replaces: UUID | None,
) -> _Preparation:
    """Authorize before a command replay, and capture the winning plan before doing any work.

    Automatic work meeting a refusal now due (`retry_policy`) makes the fresh act a person's
    retry would: it never joins the refused job again.
    """
    async with get_db_context() as db:
        source = await read_source(db, context, ref)
        existing = await find_translation(db, context, ref, part)
        jobs = NewsJobsRepository(db)
        job = await jobs.owned(context.owner, existing.job_id) if existing is not None else None
        fresh = await _is_fresh(db, existing, work_class, retry_refused)
        request = _request(context, ref, part, command_id, work_class, job, fresh, replaces)
        replay = await jobs.existing_command(context.owner, request)
        if replay is None and not await work_allowed(
            db, context.owner, request.operation, work_class
        ):
            refuse(NewsError.DISABLED, 409)
        if (fresh or replaces is not None) and replay is None:
            await _require_retryable(db, job, replaces)
        previous = (
            await jobs.read_plan(context.owner, job.id)
            if job is not None and not fresh and replaces is None
            else None
        )
        if part == TranslationPart.BODY:
            source = await known_body(db, context, ref, source)
        publication = TranslationPublication(
            ref=ref,
            language=context.language,
            part=part,
            policy=NEWS_TRANSLATION_POLICY,
            source=source,
        )
        return _Preparation(
            request,
            publication,
            previous,
            job.id if job is not None else None,
            await jobs.receipt(replay) if replay is not None else None,
            fresh,
        )


async def _partition(
    publication: TranslationPublication,
) -> tuple[TranslationPublication, LanguagePartition]:
    """Acquire public evidence and sort its words by language, under no database transaction."""
    source = publication.source
    if publication.part == TranslationPart.BODY:
        source = await acquire_body(source)
        publication = publication.model_copy(update={"source": source})
    partition = await partition_language(
        source_blocks(source, publication.part),
        language=publication.language,
        declared_language=source.source_language,
    )
    return publication.model_copy(update={"preserved_blocks": partition.preserved}), partition


async def _build_plan(publication: TranslationPublication) -> NewsCallPlan:
    """Plan the whole operation: no unit when every word is already in the reader's language."""
    publication, partition = await _partition(publication)
    if not partition.translate:
        return NewsCallPlan(config=None, units=(), publication=publication)
    config = get_llm_config_for_agent(settings, NEWS_TRANSLATION_SLOT)
    try:
        plan = await asyncio.to_thread(
            plan_translation,
            partition.translate,
            language=publication.language,
            config=config,
            context_tokens=resolve_context_window_for_slot(
                NEWS_TRANSLATION_SLOT, snapshot=config
            ).tokens,
        )
    except ValueError:
        refuse(NewsError.PLAN_TOO_LARGE, 422)
    return plan.model_copy(update={"publication": publication})


async def _bind_plan(
    context: NewsReadContext, prepared: _Preparation, plan: NewsCallPlan
) -> NewsJobReceipt:
    """Revalidate and bind atomically; two retries cannot both replace one result."""
    ref, part = prepared.publication.ref, prepared.publication.part
    async with get_db_context() as db:
        await lock_news_spend(db, context.owner)
        await read_source(db, context, ref)
        jobs = NewsJobsRepository(db)
        replay = await jobs.existing_command(context.owner, prepared.request)
        if replay is not None:
            return await jobs.receipt(replay)
        existing = await find_translation(db, context, ref, part)
        fresh = prepared.fresh or prepared.request.replaces_job_id is not None
        if fresh and existing is not None:
            if existing.job_id != prepared.existing_job:
                refuse(NewsError.CONFLICT, 409)
            await _require_retryable(
                db,
                await jobs.owned(context.owner, existing.job_id),
                prepared.request.replaces_job_id,
            )
        if not plan.units and plan.publication is not None:
            await require_translation_evidence(
                db, context.owner, plan.publication, prepared.request.work_class
            )
        receipt = await NewsAdmission(db).admit_plan(
            context.owner, prepared.request, plan, now=datetime.now(UTC)
        )
        if existing is None:
            db.add(
                NewsTranslation(
                    user_id=context.owner,
                    revision_id=ref.revision_id,
                    saved_id=ref.saved_id,
                    job_id=receipt.job_id,
                    language=context.language,
                    part=part,
                    policy=NEWS_TRANSLATION_POLICY,
                )
            )
        elif fresh:
            existing.job_id, existing.state = receipt.job_id, TranslationState.WAITING
            existing.retry_at = None
        arm_news_changed(db, context.owner)
        return receipt


async def ensure_translation(
    context: NewsReadContext,
    ref: NewsContentRef,
    *,
    part: TranslationPart,
    command_id: UUID,
    work_class: NewsWorkClass = NewsWorkClass.INTERACTIVE,
    retry_refused: bool = False,
    replaces_uncertain_job: UUID | None = None,
) -> NewsJobReceipt:
    """Reserve the whole operation, joining its winning snapshot or an explicit safe retry.

    A retry is a new command and uses the current slot; it never replays a generation
    whose invoice is uncertain. An acknowledged NEW act keeps that predecessor's
    hold and reserves its own entire cost. Automatic work cannot request either.
    """
    if (
        retry_refused or replaces_uncertain_job is not None
    ) and work_class != NewsWorkClass.INTERACTIVE:
        refuse(NewsError.CONFLICT, 409)
    if retry_refused and replaces_uncertain_job is not None:
        refuse(NewsError.CONFLICT, 409)
    prepared = await _prepare(
        context, ref, part, command_id, work_class, retry_refused, replaces_uncertain_job
    )
    if prepared.replay is not None:
        return prepared.replay
    plan = prepared.previous or await _build_plan(prepared.publication)
    receipt = await _bind_plan(context, prepared, plan)
    if not plan.units:
        # Already committed: cancellation here is recovered by the native publication sweep.
        await publish_translation(context.owner, receipt.job_id)
    return receipt


async def ensure_original(
    context: NewsReadContext,
    ref: NewsContentRef,
    *,
    part: TranslationPart,
    command_id: UUID,
    work_class: NewsWorkClass,
) -> NewsJobReceipt | None:
    """Show words already in the reader's language; admit nothing when a model is needed.

    The automatic pass calls it while the account's one paid translation waits or was
    refused: an article that needs no model is never held back by one that does.

    Args:
        context: The reader and the language they read in.
        ref: The exact owned revision or kept copy.
        part: The projection to prepare.
        command_id: This attempt's replay identity.
        work_class: The funding class of the caller; no reservation is made here.

    Returns:
        The receipt of the published projection, or of the work that already holds it; None
        when some of the words need a model: nothing was reserved and the article stays
        unprepared.
    """
    prepared = await _prepare(context, ref, part, command_id, work_class, False, None)
    if prepared.replay is not None:
        return prepared.replay
    plan = prepared.previous
    if plan is None:
        publication, partition = await _partition(prepared.publication)
        if partition.translate:
            return None
        plan = NewsCallPlan(config=None, units=(), publication=publication)
    receipt = await _bind_plan(context, prepared, plan)
    if not plan.units:
        await publish_translation(context.owner, receipt.job_id)
    return receipt
