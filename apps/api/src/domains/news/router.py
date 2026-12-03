"""Explicit News acts; operator and deployment ceilings never guard archive reads."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends

from src.domains.news.ai.door import request_news_assist
from src.domains.news.ai.reading import read_assist
from src.domains.news.ai.requests import NewsAssistCommand, NewsAssistView
from src.domains.news.api_access import (
    NEWS_ABILITY,
    NEWS_AI_ABILITY,
    NewsUser,
    discovery_rate,
    reader_context,
    write_rate,
)
from src.domains.news.api_schemas import (
    NewsDiscoveryRequest,
    NewsDiscoveryView,
    NewsJobView,
    NewsRefreshCommand,
    NewsReplaceCommand,
    NewsSavedCommand,
    NewsSavedReceipt,
    NewsSourceView,
    NewsSubscribeCommand,
    NewsTranslationCommand,
)
from src.domains.news.contracts import NewsArticleRef
from src.domains.news.discovery_receipts import open_discovery, preview_source, read_discovery
from src.domains.news.job_view import read_job_view
from src.domains.news.library import NewsLibrary
from src.domains.news.management import read_sources
from src.domains.news.manual_refresh import request_refresh
from src.domains.news.snapshot import news_snapshot
from src.domains.news.sources_service import NewsSourcesService
from src.domains.news.translation.service import ensure_translation
from src.infrastructure.database.session import get_db_context

router = APIRouter(prefix="/news", tags=["News"], dependencies=[*NEWS_ABILITY, Depends(write_rate)])


@router.post(
    "/assists", response_model=NewsAssistView, status_code=202, dependencies=NEWS_AI_ABILITY
)
async def assist_article(body: NewsAssistCommand, user: NewsUser) -> NewsAssistView:
    """Admit an explicit help request; the fair worker alone owns provider dispatch."""
    context = reader_context(user)
    receipt = await request_news_assist(context, body)
    async with news_snapshot() as db:
        return await read_assist(db, context, receipt.job_id)


@router.post("/sources/{source_id}/refresh", response_model=NewsSourceView, status_code=202)
async def refresh_source(
    source_id: UUID, body: NewsRefreshCommand, user: NewsUser
) -> NewsSourceView:
    """Record one explicit refresh; the ordinary scheduler honors its source's backpressure."""
    async with get_db_context() as db:
        await request_refresh(
            db, user.id, source_id, command_id=body.command_id, now=datetime.now(UTC)
        )
        return next(source for source in await read_sources(db, user.id) if source.id == source_id)


@router.post(
    "/sources/discover", response_model=NewsDiscoveryView, dependencies=[Depends(discovery_rate)]
)
async def discover(body: NewsDiscoveryRequest, user: NewsUser) -> NewsDiscoveryView:
    """Bounded public verification, after authentication and capability sessions have closed."""
    return await preview_source(user.id, body.url)


@router.post("/sources", response_model=NewsSourceView, status_code=201)
async def subscribe(body: NewsSubscribeCommand, user: NewsUser) -> NewsSourceView:
    """Only a server-verified owner-bound source receipt may create an abonnement."""
    proof = read_discovery(user.id, body.receipt)
    async with get_db_context() as db:
        row = await NewsSourcesService(db).subscribe_source(
            user.id, proof.candidate, command_id=body.command_id, verified_until=proof.expires_at
        )
        return next(source for source in await read_sources(db, user.id) if source.id == row.id)


@router.put("/sources/{source_id}/address", response_model=NewsSourceView)
async def replace_source(
    source_id: UUID, body: NewsReplaceCommand, user: NewsUser
) -> NewsSourceView:
    """Changing the verified address changes technical identity without merging old GUIDs."""
    candidate = open_discovery(user.id, body.receipt)
    async with get_db_context() as db:
        await NewsSourcesService(db).replace_source(
            user.id, source_id, candidate, expected_version=body.expected_version
        )
        return next(source for source in await read_sources(db, user.id) if source.id == source_id)


@router.post("/translations", response_model=NewsJobView, status_code=202)
async def prepare_translation(body: NewsTranslationCommand, user: NewsUser) -> NewsJobView:
    """Reserve the whole bounded request or reuse its existing work; this route sends no model call."""
    receipt = await ensure_translation(
        reader_context(user),
        body.ref,
        part=body.part,
        command_id=body.command_id,
        retry_refused=body.retry_refused,
        replaces_uncertain_job=body.replacement.job_id if body.replacement is not None else None,
    )
    async with news_snapshot() as db:
        return await read_job_view(db, user.id, receipt.job_id)


@router.post("/saved", response_model=NewsSavedReceipt, status_code=201)
async def keep_article(body: NewsSavedCommand, user: NewsUser) -> NewsSavedReceipt:
    """An idempotent owner copy preserves the first kept revision and its prepared locales."""
    async with get_db_context() as db:
        row = await NewsLibrary(db).save_article(
            user.id, NewsArticleRef(body.article_id, body.revision_id)
        )
        return NewsSavedReceipt(id=row.id, origin_revision_id=row.origin_revision_id)
