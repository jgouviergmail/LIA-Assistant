"""Publish a whole validated locale view in one short, owner-fenced transaction."""

from datetime import UTC, datetime
from uuid import UUID

import structlog
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import AuthorizationError, BaseAPIException
from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.news.events import arm_news_changed
from src.domains.news.job_models import NewsJobCall
from src.domains.news.job_state import NewsCallPlan, NewsJobState, NewsWorkClass
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.news.ownership import lock_news_owner
from src.domains.news.search import translated_search_text
from src.domains.news.translation.coverage import validate_plan_coverage
from src.domains.news.translation.eligibility import require_translation_evidence
from src.domains.news.translation.evidence import assemble_view, listed_words
from src.domains.news.translation.judgement import judge_translation
from src.domains.news.translation.models import NewsTranslation
from src.domains.news.translation.retry_policy import refusal_verdict
from src.domains.news.translation.schemas import (
    NewsLocaleView,
    TranslatedUnit,
    TranslationPublication,
    TranslationState,
    TranslationUnitSpec,
)
from src.domains.news.translation.storage import reserve_saved_view
from src.domains.news.translation.validation import NewsTranslationRefused, validate_unit
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)


async def _refuse(
    db: AsyncSession,
    row: NewsTranslation,
    state: TranslationState,
    *,
    job_state: NewsJobState,
    rejected: bool,
) -> None:
    """Close a projection without words, recording when it is offered again (`retry_policy`).

    A call marked dispatched left for the provider, billed or not: what refused it there would
    refuse it again at once, so the attempt counts and waits. A refusal before any call left
    (a spent allowance, a changed language, a moved revision) leaves nothing to wait for.
    """
    attempted = bool(
        await db.scalar(
            select(
                exists().where(
                    NewsJobCall.job_id == row.job_id, NewsJobCall.dispatched_at.is_not(None)
                )
            )
        )
    )
    verdict = refusal_verdict(
        uncertain=job_state == NewsJobState.UNCERTAIN,
        attempted=attempted,
        rejected=rejected and attempted,
        attempts=row.attempts,
        rules_version=row.rules_version,
        now=datetime.now(UTC),
    )
    row.state = state
    row.attempts, row.retry_at, row.rules_version = (
        verdict.attempts,
        verdict.retry_at,
        verdict.rules_version,
    )


async def _evidence_current(
    db: AsyncSession, owner: UUID, publication: TranslationPublication, work_class: NewsWorkClass
) -> bool:
    """Authority and current revision are rechecked under the account's publication fence."""
    try:
        await require_translation_evidence(db, owner, publication, work_class)
    except AuthorizationError, BaseAPIException:
        return False
    return True


async def _store_view(
    db: AsyncSession, row: NewsTranslation, view: NewsLocaleView
) -> TranslationState:
    """The complete result and its saved-library footprint enter the same transaction."""
    serialized = view.model_dump_json()
    previous_size = len(decrypt_data(row.view_encrypted).encode()) if row.view_encrypted else 0
    if row.saved_id is not None and not await reserve_saved_view(
        db,
        row.user_id,
        row.saved_id,
        len(serialized.encode()) - previous_size,
    ):
        return TranslationState.REFUSED
    row.view_encrypted = encrypt_data(serialized)
    # Lists read these columns; what they are not given still finds the article.
    listed = listed_words(view)
    row.title_text, row.preview_text = listed.title, listed.preview
    row.figures_to_check = list(listed.figures_to_check)
    row.search_text = translated_search_text(view.title, view.preview)
    return TranslationState.READY


async def _assemble(
    plan: NewsCallPlan, values: tuple[str | None, ...], *, job_id: UUID
) -> NewsLocaleView:
    """Lay the whole answer over its source, then judge it as what was asked requires.

    Args:
        plan: The frozen plan, with its publication authority.
        values: Each unit's stored answer, in order.
        job_id: The job, for the judgement's log line.

    Returns:
        The view to publish, carrying what its checks could not vouch for.

    Raises:
        ValueError: The answer does not cover its plan, or the judgement refuses it
            (a `NewsTranslationRefused`, which names its rule).
    """
    validate_plan_coverage(plan)
    publication = plan.publication
    if publication is None or len(values) != len(plan.units):
        raise ValueError("news_publication_identity")
    pairs: list[tuple[TranslationUnitSpec, TranslatedUnit]] = []
    for unit, raw in zip(plan.units, values, strict=True):
        if raw is None or unit.translation is None:
            raise ValueError("news_publication_incomplete")
        parsed = TranslatedUnit.model_validate_json(raw)
        await validate_unit(unit.translation, parsed)
        pairs.append((unit.translation, parsed))
    if not pairs:
        # Every word was already in the reader's language: no answer to judge.
        return assemble_view(publication, pairs, marks=(), now=datetime.now(UTC))
    judgement = await judge_translation(publication, pairs)
    # The facts the verdict was rendered on, never a word of the article (ADR-317).
    logger.info(
        "news_translation_judged",
        job_id=str(job_id),
        part=publication.part.value,
        spans=judgement.spans,
        figure_doubts=judgement.figure_doubts,
        foreign=judgement.foreign,
        quoted=judgement.quoted,
        untranslated_share=round(judgement.untranslated_share, 4),
        refusal=judgement.refusal,
    )
    if judgement.refusal is not None:
        raise NewsTranslationRefused(judgement.refusal)
    return assemble_view(publication, pairs, marks=judgement.marks, now=datetime.now(UTC))


def _say_unpublished(job_id: UUID, error: ValueError) -> None:
    """Say which rule refused an answer, by its code alone: an error's text may quote the answer."""
    logger.info(
        "news_translation_unpublished",
        job_id=str(job_id),
        error_type=type(error).__name__,
        refusal=error.code if isinstance(error, NewsTranslationRefused) else None,
    )


async def publish_translation(owner: UUID, job_id: UUID) -> bool:
    """A correction, unsubscribe, deletion or refused chunk cannot publish a new locale view.

    What ends without words records when it is offered again (`retry_policy`): a refusal judges
    one answer, never the article.
    """
    async with get_db_context() as db:
        row = await db.scalar(
            select(NewsTranslation).where(
                NewsTranslation.user_id == owner,
                NewsTranslation.job_id == job_id,
                NewsTranslation.state == TranslationState.WAITING,
            )
        )
        if row is None:
            return False
        jobs = NewsJobsRepository(db)
        job = await jobs.owned(owner, job_id)
        if job.state in (NewsJobState.FAILED, NewsJobState.CANCELLED, NewsJobState.UNCERTAIN):
            # A billed job that failed had its answer refused, by a rule or as unusable.
            await _refuse(
                db,
                row,
                TranslationState.REFUSED,
                job_state=job.state,
                rejected=job.state == NewsJobState.FAILED,
            )
            arm_news_changed(db, owner)
            return False
        if job.state != NewsJobState.SUCCEEDED:
            return False
        plan = await jobs.read_plan(owner, job_id)
        values = await jobs.read_results(owner, job_id)
        work_class = job.work_class
    view: NewsLocaleView | None = None
    try:
        view = await _assemble(plan, values, job_id=job_id)
    except ValueError as error:
        verdict = TranslationState.REFUSED
        _say_unpublished(job_id, error)
    else:
        verdict = TranslationState.READY
    rejected = verdict == TranslationState.REFUSED
    publication = plan.publication
    if publication is None:
        return False
    async with get_db_context() as db:
        await lock_news_owner(db, owner)
        row = await db.scalar(
            select(NewsTranslation)
            .where(
                NewsTranslation.user_id == owner,
                NewsTranslation.job_id == job_id,
                NewsTranslation.state == TranslationState.WAITING,
            )
            .with_for_update()
        )
        if row is None:
            return False
        if not await _evidence_current(db, owner, publication, work_class):
            verdict, rejected = TranslationState.STALE, False
        if verdict == TranslationState.READY and view is not None:
            verdict = await _store_view(db, row, view)
        if verdict == TranslationState.READY:
            row.state = verdict
        else:
            await _refuse(db, row, verdict, job_state=NewsJobState.SUCCEEDED, rejected=rejected)
        arm_news_changed(db, owner)
        return verdict == TranslationState.READY
