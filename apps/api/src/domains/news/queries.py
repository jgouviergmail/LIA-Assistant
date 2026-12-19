"""One SQL statement supplies exact counts, facets, cohort identity and a bounded News page."""

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from pydantic import BaseModel, Field, StrictInt
from sqlalchemy import String, cast, func, literal, select, true, tuple_
from sqlalchemy.dialects.postgresql import JSONB, aggregate_order_by
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import ColumnElement, Select
from sqlalchemy.sql.selectable import CTE, ScalarSelect

from src.core.i18n import normalize_language
from src.domains.news.cursors import NewsCursor, cursor_for
from src.domains.news.errors import NewsError, refuse
from src.domains.news.models import NewsSubscription
from src.domains.news.preferences import NewsPreferencesRepository, effective_preferences
from src.domains.news.projection import NewsProjectionRow, project_item
from src.domains.news.query_filters import (
    LabelSelection,
    advertising_filters,
    category_filters,
    read_label_selection,
    read_topics,
    structural_filters,
    textual_filters,
)
from src.domains.news.read_schemas import NewsPage, NewsQuery
from src.domains.news.selection import feed_cohort, saved_cohort
from src.domains.users.active_reader import require_active_owner_read


class _Counts(BaseModel):
    """Strictly validate the SQL aggregate boundary, including the empty-page anchor."""

    total: StrictInt = Field(ge=0, description="Exact filtered count")
    unread: StrictInt = Field(ge=0, description="Exact filtered unread count")
    unsearchable: StrictInt = Field(ge=0, description="Unprepared non-text candidates")
    untranslatable: StrictInt = Field(ge=0, description="Unprepared ones only a person retries")
    unlabelled: StrictInt = Field(ge=0, description="Readable candidates not judged yet")
    set_aside: StrictInt = Field(ge=0, description="Advertising the curation set aside")
    by_source: dict[str, StrictInt] = Field(description="Filtered source counts")
    by_translation: dict[str, StrictInt] = Field(description="Filtered locale availability counts")
    cohort_version: str = Field(description="Fingerprint of every authorized snapshot member")


@dataclass(frozen=True, slots=True)
class _Asides:
    """What the selection leaves out and says: each an exact count over the same cohort."""

    unprepared: ScalarSelect[int]
    untranslatable: ScalarSelect[int]
    unlabelled: ScalarSelect[int]
    set_aside: ColumnElement[int]


def _facets(filtered: CTE, column: ColumnElement[str]) -> ScalarSelect[object]:
    groups = (
        select(column.label("value"), func.count().label("count"))
        .select_from(filtered)
        .group_by(column)
        .subquery()
    )
    return select(
        func.coalesce(func.jsonb_object_agg(groups.c.value, groups.c.count), literal({}, JSONB))
    ).scalar_subquery()


def _cohort_version(cohort: CTE, *, labels: bool) -> ScalarSelect[str]:
    """Bounded scalar fields only; no aggregation of source bodies or private search terms.

    An article's label joins only where the selection reads labels: a label that arrives
    changes what a category or a curated selection holds, and nothing of any other.

    MD5 is a non-security change detector inside an authenticated Fernet cursor.
    Every ordered row contributes; unlike MAX(updated_at), a deletion or a change
    to an older item cannot disappear behind a newer timestamp.
    """
    token = func.concat_ws(
        ":",
        cohort.c.id,
        cohort.c.revision_id,
        cohort.c.state_version,
        cohort.c.hidden,
        cohort.c.source_version,
        func.coalesce(cast(cohort.c.saved_id, String), "-"),
        func.coalesce(cast(func.extract("epoch", cohort.c.locale_version), String), "-"),
        cohort.c.translation,
        *(
            (func.coalesce(cast(func.extract("epoch", cohort.c.label_version), String), "-"),)
            if labels
            else ()
        ),
    )
    return select(
        func.md5(
            func.coalesce(func.string_agg(token, aggregate_order_by(literal(";"), cohort.c.id)), "")
        )
    ).scalar_subquery()


def _statement(
    cohort: CTE,
    filtered: CTE,
    asides: _Asides,
    query: NewsQuery,
    cursor: NewsCursor,
    *,
    labels: bool,
    ready_preview: bool = False,
) -> Select[tuple[object, ...]]:
    counts = (
        select(
            func.count().label("total"),
            func.count().filter(~filtered.c.is_read).label("unread"),
            asides.unprepared.label("unsearchable"),
            asides.untranslatable.label("untranslatable"),
            asides.unlabelled.label("unlabelled"),
            asides.set_aside.label("set_aside"),
            _cohort_version(cohort, labels=labels).label("cohort_version"),
            _facets(
                filtered, func.coalesce(cast(filtered.c.subscription_id, String), "unknown")
            ).label("by_source"),
            _facets(filtered, filtered.c.translation).label("by_translation"),
        )
        .select_from(filtered)
        .cte("news_counts")
    )
    page = select(filtered)
    if ready_preview:
        page = page.where(filtered.c.translation == "ready")
    ascending = query.order == "oldest"
    if cursor.id is not None:
        position = tuple_(filtered.c.order_at, filtered.c.id)
        anchor = tuple_(literal(cursor.stamp), literal(cursor.id))
        page = page.where(position > anchor if ascending else position < anchor)
    order = (
        [filtered.c.order_at.asc(), filtered.c.id.asc()]
        if ascending
        else [filtered.c.order_at.desc(), filtered.c.id.desc()]
    )
    limited = page.order_by(*order).limit(query.limit + 1).cte("news_page")
    final_order = (
        [limited.c.order_at.asc(), limited.c.id.asc()]
        if ascending
        else [limited.c.order_at.desc(), limited.c.id.desc()]
    )
    return (
        select(limited, counts)
        .select_from(counts)
        .outerjoin(limited, true())
        .order_by(*final_order)
    )


def _count(cohort: CTE, *where: ColumnElement[bool]) -> ScalarSelect[int]:
    """An exact count over the authorized cohort, in the page's own statement."""
    return select(func.count()).select_from(cohort).where(*where).scalar_subquery()


def _selection_version(cohort_version: str, topics_version: str, labels: LabelSelection) -> str:
    """The fingerprint a continuation is held to: the cohort and every rule that selects in it."""
    return hashlib.sha256(
        f"{cohort_version}:{topics_version}:{labels.version}".encode()
    ).hexdigest()


async def _read_news_page(
    db: AsyncSession,
    owner: UUID,
    query: NewsQuery,
    *,
    language: str,
    ready_preview: bool,
    active_sources_only: bool = False,
    now: datetime | None = None,
    since: datetime | None = None,
) -> NewsPage:
    """Read a passive page; callers spanning topic reads use a short repeatable-read snapshot.

    No source fetch, model generation, read marking, cache write or job creation occurs.
    Page, exact totals and facet counts derive from one filtered SQL CTE. A changed
    authorized cohort refuses continuation rather than silently mixing generations.
    """
    await require_active_owner_read(db, owner)
    language = normalize_language(language)
    now = now or datetime.now(UTC)
    cursor = cursor_for(owner, query, language=language, now=now)
    topics = await read_topics(db, owner, query)
    labels = read_label_selection(
        effective_preferences(await NewsPreferencesRepository(db).read(owner)), query
    )
    cohort = (
        saved_cohort(owner, language, cursor.as_of)
        if query.surface == "saved"
        else feed_cohort(owner, language, cursor.as_of, now=now)
    )
    structural = structural_filters(cohort, query)
    if active_sources_only:
        structural += (
            cohort.c.subscription_id.in_(
                select(NewsSubscription.id).where(
                    NewsSubscription.user_id == owner, NewsSubscription.paused.is_(False)
                )
            ),
        )
    if since is not None:
        # An article with no publisher date is placed by its first observation, as the
        # feed orders it: a window on that instant leaves no source out for lacking a date.
        structural += (cohort.c.order_at >= since,)
    # What curation sets aside is counted before it is filtered out, over the same structural
    # selection: the page says how many articles it does not show, exactly.
    set_aside: ColumnElement[int] = literal(0)
    if labels.curated and not labels.set_aside:
        set_aside = (
            select(func.count())
            .select_from(cohort)
            .where(*structural, cohort.c.commercial.is_(True))
            .scalar_subquery()
        )
    structural += advertising_filters(cohort, labels)
    filtered = (
        select(cohort)
        .where(
            *structural,
            *category_filters(cohort, labels),
            *textual_filters(cohort, query, topics),
        )
        .cte("news_filtered")
    )
    asides = _Asides(
        unprepared=_count(cohort, *structural, cohort.c.translation != "ready"),
        # Of those, what nothing will prepare by itself: only the person's retry (retry_policy).
        untranslatable=_count(cohort, *structural, cohort.c.translation == "unavailable"),
        # A readable article with no label yet: no category can match it, and the page says so.
        unlabelled=_count(
            cohort, *structural, cohort.c.translation == "ready", cohort.c.categories.is_(None)
        ),
        set_aside=set_aside,
    )
    rows = (
        (
            await db.execute(
                _statement(
                    cohort,
                    filtered,
                    asides,
                    query,
                    cursor,
                    labels=labels.reads_labels,
                    ready_preview=ready_preview,
                )
            )
        )
        .mappings()
        .all()
    )
    counts = _Counts.model_validate(rows[0])
    version = _selection_version(counts.cohort_version, topics.version, labels)
    if cursor.selection is not None and cursor.selection != version:
        refuse(NewsError.STALE_CURSOR, 409)
    projected = tuple(
        project_item(
            NewsProjectionRow.model_validate(row),
            saved=query.surface == "saved",
            categories=labels.shown,
        )
        for row in rows
        if row["id"] is not None
    )
    items = projected[: query.limit]
    next_cursor: str | None = None
    if len(projected) > query.limit and not ready_preview:
        last = items[-1]
        next_cursor = cursor.model_copy(
            update={"selection": version, "stamp": last.order_at, "id": last.id}
        ).encode()
    return NewsPage(
        language=language,
        items=items,
        total=counts.total,
        unread=counts.unread,
        unsearchable=counts.unsearchable,
        untranslatable=counts.untranslatable,
        unlabelled=counts.unlabelled,
        set_aside=counts.set_aside,
        by_source=counts.by_source,
        by_translation=counts.by_translation,
        snapshot_at=cursor.as_of,
        selection_version=version,
        next_cursor=next_cursor,
    )


async def read_news_page(
    db: AsyncSession,
    owner: UUID,
    query: NewsQuery,
    *,
    language: str,
    now: datetime | None = None,
    since: datetime | None = None,
) -> NewsPage:
    """One common filtered statement supplies page, counts and facets; callers use news_snapshot.

    `since` narrows the whole selection, its counts included, to what was published (or first
    observed, for an undated article) from that instant on — a window that leaves no source out
    for lacking a date, unlike the query's own publication filter (a reader of a window: the
    feed, ADR-422).
    """
    return await _read_news_page(
        db, owner, query, language=language, now=now, ready_preview=False, since=since
    )


async def read_news_preview(
    db: AsyncSession,
    owner: UUID,
    *,
    language: str,
    limit: int,
    now: datetime | None = None,
    active_sources_only: bool = False,
    since: datetime | None = None,
) -> NewsPage:
    """Ready display rows with whole-feed counts, in that same statement and without hidden work.

    The preview has no continuation: its count intentionally includes unread and
    unprepared rows absent from the few localized titles it shows. `since` narrows the
    whole selection, its counts included, to what was published (or first observed, for an
    undated article) from that instant on.
    """
    return await _read_news_page(
        db,
        owner,
        NewsQuery(limit=limit),
        language=language,
        now=now,
        ready_preview=True,
        active_sources_only=active_sources_only,
        since=since,
    )
