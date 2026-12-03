"""Indexed private result histories; no LLM, source fetch or implicit act."""

from sqlalchemy import Subquery, func, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import NEWS_AI_HISTORY_PAGE_SIZE
from src.core.security.utils import decrypt_data
from src.domains.news.ai.identity import evidence_key
from src.domains.news.ai.options import NEWS_ASSIST_OPTIONS
from src.domains.news.ai.reading import read_assist
from src.domains.news.ai.requests import (
    NewsAssistHistory,
    NewsAssistHistoryEntry,
    NewsAssistHistoryQuery,
    NewsAssistView,
    NewsFeedAssist,
)
from src.domains.news.ai.schemas import NewsAssistKind
from src.domains.news.errors import NewsError, refuse
from src.domains.news.job_models import NewsJob
from src.domains.news.job_state import NewsCallPlan, NewsJobState, NewsOperation, NewsWorkClass
from src.domains.news.models import NewsPreferences
from src.domains.news.translation.evidence import read_source
from src.domains.news.translation.schemas import NewsReadContext


def _entry(job: NewsJob) -> NewsAssistHistoryEntry:
    if job.plan_encrypted is None:
        refuse(NewsError.CONFLICT, 409)
    plan = NewsCallPlan.model_validate_json(decrypt_data(job.plan_encrypted))
    snapshot = plan.units[0].assist if plan.units else None
    if snapshot is None:
        refuse(NewsError.CONFLICT, 409)
    return NewsAssistHistoryEntry(
        job_id=job.id,
        action=snapshot.action,
        question=snapshot.question,
        scope=(
            "preview"
            if all(article.scope == "preview" for article in snapshot.evidence.documents)
            else "body"
        ),
        state=job.state,
        created_at=job.created_at,
    )


async def read_assist_history(
    db: AsyncSession, context: NewsReadContext, query: NewsAssistHistoryQuery
) -> NewsAssistHistory:
    """The SQL window counts the whole set; only the newest rows are decrypted and projected."""
    for ref in query.refs:
        await read_source(db, context, ref)
    rows = (
        await db.execute(
            select(NewsJob, func.count().over())
            .where(
                NewsJob.user_id == context.owner,
                NewsJob.canonical_id.is_(None),
                NewsJob.plan_encrypted.is_not(None),
                NewsJob.evidence_key == evidence_key(context.language, query.refs),
                NewsJob.work_class == NewsWorkClass.INTERACTIVE,
            )
            .order_by(NewsJob.created_at.desc(), NewsJob.id.desc())
            .limit(NEWS_AI_HISTORY_PAGE_SIZE)
        )
    ).all()
    return NewsAssistHistory(
        items=tuple(_entry(job) for job, _ in rows), total=rows[0][1] if rows else 0
    )


async def read_feed_assists(
    db: AsyncSession, context: NewsReadContext
) -> tuple[NewsFeedAssist, ...]:
    """Options switched off hide their panel, retaining their underlying record by identity."""
    preferences = await db.get(NewsPreferences, context.owner)
    if preferences is None:
        return ()
    enabled = tuple(
        kind for kind, enabled, _ in NEWS_ASSIST_OPTIONS if getattr(preferences, enabled.key)
    )
    if not enabled:
        return ()
    # Each option reads one indexed newest attempt and one newest success. The
    # full history is never ranked; a long failed streak cannot evict the last answer.
    candidates = (
        _latest_job(context, NewsOperation(kind.value), successful=successful)
        for kind in enabled
        for successful in (False, True)
    )
    rows = union_all(*(select(candidate) for candidate in candidates)).subquery()
    identities = (
        await db.execute(
            select(rows.c.id, rows.c.operation, rows.c.created_at)
            .distinct()
            .order_by(rows.c.operation, rows.c.created_at.desc(), rows.c.id.desc())
        )
    ).all()
    panels: dict[NewsAssistKind, NewsFeedAssist] = {}
    for identity, operation, _ in identities:
        view = await read_assist(db, context, identity)
        kind = NewsAssistKind(operation.value)
        if kind not in panels:
            panels[kind] = NewsFeedAssist(action=kind, current=view, previous=None)
        elif panels[kind].current.answer is None and view.answer is not None:
            panels[kind].previous = view
    return tuple(panels.values())


async def read_feed_brief(db: AsyncSession, context: NewsReadContext) -> NewsAssistView | None:
    """The newest WRITTEN digest of the feed, for a surface that only shows it (the home card).

    Args:
        db: Owned snapshot session, never held over an external request.
        context: The reader and their language.

    Returns:
        The digest and its evidence, or none: the option is off, nothing was written in this
        language yet, or the articles it was written from left (a withheld answer is not a
        brief). Reading it never admits, retries or bills anything.
    """
    preferences = await db.get(NewsPreferences, context.owner)
    if preferences is None or not preferences.digest_enabled:
        return None
    newest = _latest_job(context, NewsOperation.DIGEST, successful=True)
    identity = await db.scalar(select(newest.c.id))
    if identity is None:
        return None
    view = await read_assist(db, context, identity)
    return view if view.answer is not None else None


def _latest_job(
    context: NewsReadContext, operation: NewsOperation, *, successful: bool
) -> Subquery:
    """The two history indexes bound both reads, including a long failed suffix."""
    statement = select(NewsJob.id, NewsJob.operation, NewsJob.created_at).where(
        NewsJob.user_id == context.owner,
        NewsJob.canonical_id.is_(None),
        NewsJob.plan_encrypted.is_not(None),
        NewsJob.work_class == NewsWorkClass.OPTIONAL,
        NewsJob.assist_language == context.language,
        NewsJob.operation == operation,
    )
    if successful:
        statement = statement.where(NewsJob.state == NewsJobState.SUCCEEDED)
    return statement.order_by(NewsJob.created_at.desc(), NewsJob.id.desc()).limit(1).subquery()
