"""Fair metadata preparation; what a pass cannot pay for never hides what needs no model.

Two rhythms, on purpose. An article whose words are already in its reader's language costs
nothing to show: it is shown in the pass that brings it (`prepare_arrived_originals`). What
needs a model waits for the account's own sweep, which holds the paid door
(`prepare_news_metadata`): each foreign title of its window is admitted while the allowance
has room and the account's queue is not full (`NEWS_TRANSLATION_QUEUE_MAX`).
"""

from collections.abc import Sequence
from datetime import datetime
from itertools import groupby
from uuid import UUID, uuid4

import structlog
from sqlalchemy import (
    DateTime,
    Select,
    SQLColumnExpression,
    String,
    and_,
    case,
    exists,
    func,
    literal,
    or_,
    select,
    update,
)
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import (
    NEWS_ARRIVAL_ORIGINALS_MAX,
    NEWS_METADATA_SCAN_ARTICLES,
    NEWS_TRANSLATION_POLICY,
)
from src.core.exceptions import BaseAPIException
from src.core.i18n import normalize_language
from src.domains.news.access import news_enabled
from src.domains.news.job_state import NewsWorkClass
from src.domains.news.models import (
    NewsArticle,
    NewsArticleRevision,
    NewsArticleState,
    NewsPreferences,
    NewsSource,
    NewsSubscription,
)
from src.domains.news.retention import live_article_for
from src.domains.news.translation.models import NewsTranslation
from src.domains.news.translation.retry_policy import offered_again
from src.domains.news.translation.schemas import NewsContentRef, NewsReadContext, TranslationPart
from src.domains.news.translation.service import ensure_original, ensure_translation
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)


async def _canonical_languages(db: AsyncSession) -> SQLColumnExpression[str]:
    """Normalize observed stored spellings through the native door, never a SQL approximation."""
    spellings = (
        await db.scalars(
            select(User.language)
            .join(
                NewsPreferences,
                NewsPreferences.user_id == User.id,
            )
            .where(NewsPreferences.enabled.is_(True))
            .distinct()
        )
    ).all()
    aliases = [
        (User.language == raw, literal(normalize_language(raw), type_=String()))
        for raw in spellings
        if normalize_language(raw) != raw
    ]
    return case(*aliases, else_=User.language) if aliases else User.language


def _unprepared[Row: tuple[object, ...]](
    statement: Select[Row], language: SQLColumnExpression[str], *, now: datetime
) -> Select[Row]:
    """Narrow a selection to each reader's live, shown revisions with no words of theirs yet.

    One door for « who waits for which revision »: the account's sweep and the arrival of an
    article ask the same question, and must never answer it differently.

    Args:
        statement: The columns wanted, over `User`, `NewsPreferences` and `NewsArticle`.
        language: Each reader's canonical language, as a SQL expression.
        now: The pass's aware instant.

    Returns:
        The statement joined to the readers' subscriptions and bounded to what is unprepared.
    """
    # A projection holds its article unless it is a refusal offered again (`retry_policy`).
    translated = exists().where(
        NewsTranslation.user_id == User.id,
        NewsTranslation.revision_id == NewsArticle.current_revision_id,
        NewsTranslation.language == language,
        NewsTranslation.part == TranslationPart.METADATA,
        NewsTranslation.policy == NEWS_TRANSLATION_POLICY,
        ~offered_again(
            NewsTranslation.state,
            NewsTranslation.retry_at,
            NewsTranslation.rules_version,
            now=now,
        ),
    )
    hidden = exists().where(
        NewsArticleState.user_id == User.id,
        NewsArticleState.article_id == NewsArticle.id,
        NewsArticleState.hidden.is_(True),
    )
    return (
        statement.join(NewsPreferences, NewsPreferences.user_id == User.id)
        .join(NewsSubscription, NewsSubscription.user_id == User.id)
        .join(NewsSource, NewsSource.id == NewsSubscription.source_id)
        .join(NewsArticle, NewsArticle.source_id == NewsSource.id)
        .where(
            User.is_active.is_(True),
            User.deleted_at.is_(None),
            NewsPreferences.enabled.is_(True),
            NewsSubscription.paused.is_(False),
            live_article_for(User.id, now=now),
            NewsArticle.current_revision_id.is_not(None),
            or_(NewsSource.user_id.is_(None), NewsSource.user_id == User.id),
            ~translated,
            ~hidden,
        )
    )


async def take_arrived_candidates(
    db: AsyncSession, *, now: datetime, sources: tuple[UUID, ...], limit: int
) -> tuple[tuple[NewsReadContext, NewsContentRef], ...]:
    """Every reader's unprepared revisions that this pass itself fetched, newest first.

    Only what the pass brought: a revision fetched earlier and still unprepared needs a
    model or waits for one, and is its account's sweep to examine. Reading a source again
    therefore never re-examines its backlog.

    Args:
        db: The caller's short read transaction.
        now: The pass's aware instant: the one its revisions were fetched at.
        sources: The sources whose reading this pass settled.
        limit: The most candidates taken; what is left waits for its account's sweep.

    Returns:
        The reader and the revision of each candidate, a reader's own kept together.
    """
    if not sources or limit <= 0 or not await news_enabled(db):
        return ()
    language = await _canonical_languages(db)
    rows = (
        await db.execute(
            _unprepared(
                select(
                    User.id.label("owner"),
                    User.language,
                    NewsArticle.id.label("article"),
                    NewsArticle.current_revision_id.label("revision"),
                ),
                language,
                now=now,
            )
            .join(NewsArticleRevision, NewsArticleRevision.id == NewsArticle.current_revision_id)
            .where(NewsSource.id.in_(sources), NewsArticleRevision.fetched_at >= now)
            .order_by(User.id, NewsArticle.first_seen_at.desc(), NewsArticle.id)
            .limit(limit)
        )
    ).all()
    return tuple(
        (
            NewsReadContext(row.owner, normalize_language(row.language)),
            NewsContentRef(article_id=row.article, revision_id=row.revision),
        )
        for row in rows
    )


async def take_metadata_candidates(
    db: AsyncSession,
    *,
    now: datetime,
    limit: int,
    owners: tuple[UUID, ...] | None = None,
) -> tuple[tuple[NewsReadContext, NewsContentRef], ...]:
    """Take each enabled account's next unprepared revisions, advancing its cursors first.

    An account's window holds up to ``NEWS_METADATA_SCAN_ARTICLES`` revisions, newest first,
    starting after the last one its previous pass examined and wrapping to the newest when
    the backlog ends. An article the pass could not prepare (words nobody can pay for, a
    translation that waits its turn) is therefore passed, never met again before every other
    one was examined: it cannot hide an article that needs no model.

    Jobs own paid work; the cursors only order the examination. Overlapping readers still
    join the same durable identity.

    Args:
        db: The caller's short transaction; it commits before any preparation.
        now: The pass's aware instant.
        limit: The most accounts served by this pass.
        owners: The accounts whose sweep is due, or every enabled account.

    Returns:
        The reader and the revision of each candidate, grouped by account in the order the
        accounts are served, then in the order of examination.
    """
    if limit <= 0 or not await news_enabled(db):
        return ()
    language = await _canonical_languages(db)
    # Newest first, the identity breaking a collection's ties: what stands at or before the
    # cursor was examined in this cycle and comes after everything that was not.
    examined = and_(
        NewsPreferences.translation_scan_at.is_not(None),
        or_(
            NewsArticle.first_seen_at > NewsPreferences.translation_scan_at,
            and_(
                NewsArticle.first_seen_at == NewsPreferences.translation_scan_at,
                NewsArticle.id <= NewsPreferences.translation_scan_id,
            ),
        ),
    )
    ranked = (
        _unprepared(
            select(
                User.id.label("owner"),
                User.language,
                NewsArticle.id.label("article"),
                NewsArticle.current_revision_id.label("revision"),
                NewsArticle.first_seen_at.label("seen_at"),
                NewsPreferences.last_translation_attempt_at,
                func.row_number()
                .over(
                    partition_by=User.id,
                    order_by=(examined, NewsArticle.first_seen_at.desc(), NewsArticle.id),
                )
                .label("position"),
            ),
            language,
            now=now,
        )
        .where(User.id.in_(owners) if owners is not None else literal(True))
        .subquery()
    )
    served = (
        select(ranked.c.owner)
        .where(ranked.c.position == 1)
        .order_by(ranked.c.last_translation_attempt_at.asc().nullsfirst(), ranked.c.owner)
        .limit(limit)
    )
    rows = (
        await db.execute(
            select(ranked)
            .where(
                ranked.c.owner.in_(served),
                ranked.c.position <= NEWS_METADATA_SCAN_ARTICLES,
            )
            .order_by(
                ranked.c.last_translation_attempt_at.asc().nullsfirst(),
                ranked.c.owner,
                ranked.c.position,
            )
        )
    ).all()
    last = {row.owner: row for row in rows}
    for owner, row in last.items():
        await db.execute(
            update(NewsPreferences)
            .where(NewsPreferences.user_id == owner)
            .values(
                translation_scan_at=row.seen_at,
                translation_scan_id=row.article,
                last_translation_attempt_at=func.greatest(
                    NewsPreferences.last_translation_attempt_at,
                    literal(now, type_=DateTime(timezone=True)),
                ),
            )
        )
    return tuple(
        (
            NewsReadContext(row.owner, normalize_language(row.language)),
            NewsContentRef(article_id=row.article, revision_id=row.revision),
        )
        for row in rows
    )


async def _serve_account(candidates: Sequence[tuple[NewsReadContext, NewsContentRef]]) -> None:
    """Prepare one account's window: every original at once, every translation it may pay.

    Each article that needs a model is offered to the paid door, which admits it while the
    allowance has room and the account's queue is not full. Once the door says no (budget,
    queue, consent), the rest of the window is shown only where it needs none: what the pass
    cannot pay for never costs a reader their own language.
    """
    paid_door_open = True
    for context, ref in candidates:
        try:
            if paid_door_open:
                await ensure_translation(
                    context,
                    ref,
                    part=TranslationPart.METADATA,
                    command_id=uuid4(),
                    work_class=NewsWorkClass.AUTOMATIC,
                )
            else:
                await ensure_original(
                    context,
                    ref,
                    part=TranslationPart.METADATA,
                    command_id=uuid4(),
                    work_class=NewsWorkClass.AUTOMATIC,
                )
        except BaseAPIException as error:
            paid_door_open = False
            logger.info("news_metadata_admission_skipped", status=error.status_code)
        except Exception:
            logger.exception("news_metadata_preparation_failed", owner_id=str(context.owner))


async def prepare_arrived_originals(
    *, now: datetime, sources: tuple[UUID, ...]
) -> tuple[UUID, ...]:
    """Show, as they arrive, the articles whose words are already in their reader's language.

    Neither a model nor a reservation is involved, so no cadence applies: an article in its
    reader's language is readable in the pass that brought it, whatever the account's sweep
    period. An article that needs a model is left untouched: the account's own sweep holds
    the paid door, at its own rhythm.

    Args:
        now: The pass's aware instant.
        sources: The sources whose reading this pass settled.

    Returns:
        The accounts that gained a readable article, in the order served: what was just
        made readable can be judged in this same pass.
    """
    if not settings.news_enabled or not sources:
        return ()
    async with get_db_context() as db:
        candidates = await take_arrived_candidates(
            db, now=now, sources=sources, limit=NEWS_ARRIVAL_ORIGINALS_MAX
        )
    served: dict[UUID, None] = {}
    for context, ref in candidates:
        try:
            receipt = await ensure_original(
                context,
                ref,
                part=TranslationPart.METADATA,
                command_id=uuid4(),
                work_class=NewsWorkClass.AUTOMATIC,
            )
        except BaseAPIException as error:
            logger.info("news_metadata_admission_skipped", status=error.status_code)
        except Exception:
            logger.exception("news_metadata_preparation_failed", owner_id=str(context.owner))
        else:
            if receipt is not None:
                served.setdefault(context.owner)
    return tuple(served)


async def prepare_news_metadata(*, now: datetime, owners: tuple[UUID, ...] | None = None) -> None:
    """Prepare bounded metadata only; never fetch a body or invoke a provider here."""
    if not settings.news_enabled:
        return
    async with get_db_context() as db:
        candidates = await take_metadata_candidates(
            db,
            now=now,
            limit=settings.news_collection_batch,
            owners=owners,
        )
    for _, window in groupby(candidates, key=lambda candidate: candidate[0].owner):
        await _serve_account(tuple(window))
