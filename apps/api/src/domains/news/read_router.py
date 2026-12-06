"""News records stay readable and manageable when collection or enrichment is disabled."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import RedirectResponse

from src.domains.news.ai.history import read_assist_history, read_feed_assists
from src.domains.news.ai.reading import read_assist
from src.domains.news.ai.requests import (
    NewsAssistHistory,
    NewsAssistHistoryQuery,
    NewsAssistView,
    NewsFeedAssist,
)
from src.domains.news.api_access import NewsUser, read_rate, reader_context, write_rate
from src.domains.news.api_schemas import (
    NewsJobView,
    NewsPreferencesCommand,
    NewsReadAllView,
    NewsSourcePatchCommand,
    NewsSourceView,
    NewsStateCommand,
    NewsStateView,
    NewsTopicCommand,
    NewsTopicCreateCommand,
    NewsTopicView,
)
from src.domains.news.article_service import current_ref, read_news_article
from src.domains.news.article_states import NewsReading
from src.domains.news.contracts import NewsArticleRef
from src.domains.news.errors import NewsError, refuse
from src.domains.news.job_view import read_job_view
from src.domains.news.labels.automatic import labelling_offered
from src.domains.news.library import NewsLibrary
from src.domains.news.limits import NewsLimits, read_limits
from src.domains.news.management import read_sources, read_topic_views, topic_view
from src.domains.news.preferences import NewsPreferencesService
from src.domains.news.queries import read_news_page
from src.domains.news.read_schemas import NewsArticleView, NewsPage, NewsQuery
from src.domains.news.schemas import NewsPreferencesView
from src.domains.news.snapshot import news_snapshot
from src.domains.news.sources.normalization import article_destination
from src.domains.news.sources_service import NewsSourcesService
from src.domains.news.topics import NewsTopicsService
from src.domains.news.translation.evidence import read_source
from src.domains.news.translation.schemas import NewsContentRef
from src.domains.news.usage_today import read_news_usage_today
from src.domains.shared.usage_today import UsageToday
from src.infrastructure.database.session import get_db_context

router = APIRouter(prefix="/news", tags=["News records"], dependencies=[Depends(read_rate)])
_WRITE = [Depends(write_rate)]


@router.post("/assists/history", response_model=NewsAssistHistory)
async def assist_history(body: NewsAssistHistoryQuery, user: NewsUser) -> NewsAssistHistory:
    """Private selectors stay out of URLs; this POST is a strictly passive reading."""
    async with news_snapshot() as db:
        return await read_assist_history(db, reader_context(user), body)


@router.get("/assists/feed", response_model=tuple[NewsFeedAssist, ...])
async def feed_assists(user: NewsUser) -> tuple[NewsFeedAssist, ...]:
    """Already retained optional results; opening the feed never starts editorial work."""
    async with news_snapshot() as db:
        return await read_feed_assists(db, reader_context(user))


@router.get("/assists/{job_id}", response_model=NewsAssistView)
async def assist_result(job_id: UUID, user: NewsUser) -> NewsAssistView:
    """Read an authorized retained result and its original invoice without spending."""
    async with news_snapshot() as db:
        return await read_assist(db, reader_context(user), job_id)


@router.get("/usage/today", response_model=UsageToday)
async def usage(user: NewsUser) -> UsageToday:
    """What News cost this account today, by function: a record, read whatever the switch says."""
    async with news_snapshot() as db:
        return await read_news_usage_today(db, user.id, now=datetime.now(UTC))


@router.get("/limits", response_model=NewsLimits)
async def limits(user: NewsUser) -> NewsLimits:
    """Keep the settings form's bounds identical to current command admission."""
    async with news_snapshot() as db:
        preferences = await NewsPreferencesService(db).read_preferences(user.id)
        return read_limits(preferences, labelling=await labelling_offered(db))


@router.post("/query", response_model=NewsPage)
async def query_news(body: NewsQuery, user: NewsUser) -> NewsPage:
    """A passive POST keeps sensitive search terms out of URLs, logs and referrers."""
    async with news_snapshot() as db:
        return await read_news_page(db, user.id, body, language=reader_context(user).language)


@router.get("/articles/{article_id}", response_model=NewsArticleView)
async def article(
    article_id: UUID, user: NewsUser, revision_id: UUID | None = None
) -> NewsArticleView:
    """Open an exact owned revision or resolve the current one without marking it read."""
    async with news_snapshot() as db:
        ref = (
            NewsContentRef(article_id=article_id, revision_id=revision_id)
            if revision_id is not None
            else await current_ref(db, user.id, article_id)
        )
        return await read_news_article(db, reader_context(user), ref)


@router.get("/saved/{saved_id}", response_model=NewsArticleView)
async def saved_article(saved_id: UUID, user: NewsUser) -> NewsArticleView:
    """A kept copy is authorized by its own identity, even after its publisher source is removed."""
    async with news_snapshot() as db:
        return await read_news_article(db, reader_context(user), NewsContentRef(saved_id=saved_id))


async def _original_source(ref: NewsContentRef, user: NewsUser) -> RedirectResponse:
    """Resolve an owned stored URL only; this read makes no publisher or model request."""
    async with news_snapshot() as db:
        source = await read_source(db, reader_context(user), ref)
    destination = article_destination(source.url)
    if destination is None:
        refuse(NewsError.NOT_FOUND, 404)
    return RedirectResponse(
        destination,
        status_code=303,
        headers={"Cache-Control": "private, no-store", "Referrer-Policy": "no-referrer"},
    )


@router.get("/articles/{article_id}/source", response_class=RedirectResponse)
async def article_source(article_id: UUID, revision_id: UUID, user: NewsUser) -> RedirectResponse:
    """A card opens exactly the publisher revision it showed, without marking it read."""
    return await _original_source(
        NewsContentRef(article_id=article_id, revision_id=revision_id), user
    )


@router.get("/saved/{saved_id}/source", response_class=RedirectResponse)
async def saved_source(saved_id: UUID, user: NewsUser) -> RedirectResponse:
    """An independent copy retains its source link after unsubscribing."""
    return await _original_source(NewsContentRef(saved_id=saved_id), user)


@router.delete("/saved/{saved_id}", status_code=204, dependencies=_WRITE)
async def delete_saved(saved_id: UUID, user: NewsUser) -> Response:
    """Deleting one's record remains available when the ability is off."""
    async with get_db_context() as db:
        await NewsLibrary(db).delete_saved(user.id, saved_id)
    return Response(status_code=204)


@router.patch("/articles/{article_id}/state", response_model=NewsStateView, dependencies=_WRITE)
async def article_state(article_id: UUID, body: NewsStateCommand, user: NewsUser) -> NewsStateView:
    """Only an explicit command changes read/hide state, under the displayed revision/version."""
    async with get_db_context() as db:
        row = await NewsReading(db).set_state(
            user.id,
            NewsArticleRef(article_id, body.revision_id),
            body.patch,
            expected_version=body.expected_version,
        )
        return NewsStateView.model_validate(row)


@router.post("/read-all", response_model=NewsReadAllView, dependencies=_WRITE)
async def read_all(user: NewsUser) -> NewsReadAllView:
    """Mark every article the feed lists read at its shown revision: one explicit command."""
    async with get_db_context() as db:
        marked = await NewsReading(db).mark_all_read(user.id, now=datetime.now(UTC))
    return NewsReadAllView(marked=marked)


@router.get("/preferences", response_model=NewsPreferencesView)
async def preferences(user: NewsUser) -> NewsPreferencesView:
    """Reading defaults creates neither a preference row nor a job."""
    async with get_db_context() as db:
        return await NewsPreferencesService(db).read_preferences(user.id)


@router.patch("/preferences", response_model=NewsPreferencesView, dependencies=_WRITE)
async def patch_preferences(body: NewsPreferencesCommand, user: NewsUser) -> NewsPreferencesView:
    """Keep personal choices editable independently from the operator's capability ceiling."""
    async with get_db_context() as db:
        return await NewsPreferencesService(db).save_preferences(
            user.id, body.patch, expected_version=body.expected_version
        )


@router.get("/sources", response_model=tuple[NewsSourceView, ...])
async def sources(user: NewsUser) -> tuple[NewsSourceView, ...]:
    """Read exact local counts and collection evidence, with no publisher request."""
    async with news_snapshot() as db:
        return await read_sources(db, user.id)


@router.patch("/sources/{source_id}", response_model=NewsSourceView, dependencies=_WRITE)
async def patch_source(
    source_id: UUID, body: NewsSourcePatchCommand, user: NewsUser
) -> NewsSourceView:
    """Pause or edit an existing choice without changing its technical source address."""
    async with get_db_context() as db:
        await NewsSourcesService(db).update_subscription(
            user.id, source_id, body.patch, expected_version=body.expected_version
        )
        return next(row for row in await read_sources(db, user.id) if row.id == source_id)


@router.delete("/sources/{source_id}", status_code=204, dependencies=_WRITE)
async def delete_source(
    source_id: UUID, user: NewsUser, expected_version: int = Query(ge=1)
) -> Response:
    """Unsubscribe through the owner/version fence; independent kept copies survive."""
    async with get_db_context() as db:
        await NewsSourcesService(db).unsubscribe(
            user.id, source_id, expected_version=expected_version
        )
    return Response(status_code=204)


@router.get("/topics", response_model=tuple[NewsTopicView, ...])
async def topics(user: NewsUser) -> tuple[NewsTopicView, ...]:
    """Read explicit rules only, never infer or consult learned interests."""
    async with get_db_context() as db:
        return await read_topic_views(db, user.id)


@router.post("/topics", response_model=NewsTopicView, status_code=201, dependencies=_WRITE)
async def create_topic(body: NewsTopicCreateCommand, user: NewsUser) -> NewsTopicView:
    """Create one private bounded rule set; this command calls no model."""
    async with get_db_context() as db:
        return topic_view(
            await NewsTopicsService(db).save_topic(
                user.id,
                body.rules,
                expected_version=body.expected_version,
                creation_command=body.command_id,
            )
        )


@router.put("/topics/{topic_id}", response_model=NewsTopicView, dependencies=_WRITE)
async def update_topic(topic_id: UUID, body: NewsTopicCommand, user: NewsUser) -> NewsTopicView:
    """Replace exactly the displayed version of an owned topic."""
    async with get_db_context() as db:
        return topic_view(
            await NewsTopicsService(db).save_topic(
                user.id, body.rules, expected_version=body.expected_version, topic_id=topic_id
            )
        )


@router.delete("/topics/{topic_id}", status_code=204, dependencies=_WRITE)
async def delete_topic(
    topic_id: UUID, user: NewsUser, expected_version: int = Query(ge=1)
) -> Response:
    """Keep deletion independent from collection/enrichment availability."""
    async with get_db_context() as db:
        await NewsTopicsService(db).delete_topic(
            user.id, topic_id, expected_version=expected_version
        )
    return Response(status_code=204)


@router.get("/jobs/{job_id}", response_model=NewsJobView)
async def job(job_id: UUID, user: NewsUser) -> NewsJobView:
    """Observe an owned job without advancing it or retrying any provider call."""
    async with news_snapshot() as db:
        return await read_job_view(db, user.id, job_id)
