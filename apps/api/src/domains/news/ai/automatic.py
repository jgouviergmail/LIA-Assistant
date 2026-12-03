"""Independent fair cursors for optional feed work; only admitted jobs own paid effects."""

import hashlib
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid5

import structlog
from sqlalchemy import DateTime, Interval, and_, case, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import NEWS_AI_POLICY
from src.core.exceptions import BaseAPIException
from src.core.i18n import normalize_language
from src.domains.news.access import news_enabled
from src.domains.news.admission import NewsAdmission
from src.domains.news.ai.door import build_assist_plan
from src.domains.news.ai.feed import prepare_feed_evidence
from src.domains.news.ai.options import NEWS_ASSIST_OPTIONS
from src.domains.news.ai.schemas import NewsAssistKind
from src.domains.news.events import arm_news_changed
from src.domains.news.job_state import NewsJobRequest, NewsOperation, NewsWorkClass
from src.domains.news.jobs_repository import NewsJobsRepository
from src.domains.news.models import NewsPreferences
from src.domains.news.translation.schemas import NewsReadContext
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)


async def take_assist_candidates(
    db: AsyncSession,
    *,
    now: datetime,
    limit: int,
    owners: tuple[UUID, ...] | None = None,
) -> tuple[tuple[NewsReadContext, NewsAssistKind], ...]:
    """Advance an option before any admission, so empty/refused accounts cannot monopolize a pass."""
    if limit <= 0 or not await news_enabled(db, enrichment=True):
        return ()
    instant = literal(now, type_=DateTime(timezone=True))
    interval = func.coalesce(
        NewsPreferences.frequency_minutes, settings.news_refresh_minutes
    ) * literal(timedelta(minutes=1), type_=Interval())
    due = [
        and_(enabled.is_(True), or_(stamp.is_(None), stamp <= instant - interval))
        for _, enabled, stamp in NEWS_ASSIST_OPTIONS
    ]
    origin = datetime.min.replace(tzinfo=UTC)
    oldest = func.least(
        *(
            case(
                (
                    enabled.is_(True),
                    func.coalesce(stamp, literal(origin, type_=DateTime(timezone=True))),
                ),
                else_=instant,
            )
            for _, enabled, stamp in NEWS_ASSIST_OPTIONS
        )
    )
    rows = (
        await db.execute(
            select(NewsPreferences, User.language)
            .join(User, User.id == NewsPreferences.user_id)
            .where(
                NewsPreferences.enabled.is_(True),
                User.id.in_(owners) if owners is not None else literal(True),
                User.is_active.is_(True),
                User.deleted_at.is_(None),
                or_(*due),
            )
            .order_by(oldest, NewsPreferences.user_id)
            .limit(limit)
            .with_for_update(of=NewsPreferences, skip_locked=True)
        )
    ).all()
    selected: list[tuple[NewsReadContext, NewsAssistKind]] = []
    for preferences, language in rows:
        eligible = [
            (getattr(preferences, stamp.key) or origin, index, kind, stamp.key)
            for index, (kind, enabled, stamp) in enumerate(NEWS_ASSIST_OPTIONS)
            if getattr(preferences, enabled.key)
        ]
        _, _, kind, field = min(eligible)
        setattr(preferences, field, now)
        selected.append((NewsReadContext(preferences.user_id, normalize_language(language)), kind))
    await db.flush()
    return tuple(selected)


async def _prepare(context: NewsReadContext, kind: NewsAssistKind, now: datetime) -> None:
    snapshot = await prepare_feed_evidence(context, kind, now=now)
    if snapshot is None:
        return
    # A changed count alone does not buy another generation of the same words.
    # Nor does an illustration that arrived since: the words read are the same.
    meaning = snapshot.model_dump_json(
        exclude={"evidence": {"total": True, "documents": {"__all__": {"has_image"}}}}
    )
    identity = hashlib.sha256(f"{NEWS_AI_POLICY}:{meaning}".encode()).hexdigest()
    request = NewsJobRequest(
        command_id=uuid5(context.owner, identity),
        operation=NewsOperation(kind.value),
        identity=identity,
        work_class=NewsWorkClass.OPTIONAL,
    )
    async with get_db_context() as db:
        if await NewsJobsRepository(db).existing_command(context.owner, request) is not None:
            return
    plan = await build_assist_plan(snapshot)
    async with get_db_context() as db:
        await NewsAdmission(db).admit_plan(context.owner, request, plan, now=now)
        arm_news_changed(db, context.owner)


async def prepare_news_assists(*, now: datetime, owners: tuple[UUID, ...] | None = None) -> None:
    """Never sends a model call; durable fair jobs alone dispatch and account for work."""
    async with get_db_context() as db:
        candidates = await take_assist_candidates(
            db, now=now, limit=settings.news_collection_batch, owners=owners
        )
    for context, kind in candidates:
        try:
            await _prepare(context, kind, now)
        except BaseAPIException as error:
            logger.info(
                "news_assist_admission_skipped", status=error.status_code, action=kind.value
            )
        except Exception:
            logger.exception(
                "news_assist_preparation_failed", owner_id=str(context.owner), action=kind.value
            )
