"""Explicit read-only public research for rehearsal; no ordinary graph or delegated tool."""

import asyncio
from time import perf_counter
from uuid import UUID

import structlog
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import (
    TRAINING_RESEARCH_EXCERPT_MAX_CHARS,
    TRAINING_RESEARCH_SOURCES_MAX,
    TRAINING_RESEARCH_TITLE_MAX_CHARS,
)
from src.core.exceptions import AuthorizationError
from src.domains.connectors.clients.brave_search_client import BraveSearchClient
from src.domains.connectors.clients.normalizers.html_text import html_to_text
from src.domains.connectors.instance_search import WebLink, search_instance
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.service import ConnectorService
from src.domains.feature_switches.guard import require_capability_fresh
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.shared.consultation_sink import consultation_collector
from src.domains.shared.consultation_surfaces import record_surface_consultations
from src.domains.training.research_policy import research_network_seconds
from src.domains.training.research_schemas import (
    ResearchProvider,
    ResearchResult,
    ResearchSource,
    SearchIntent,
)
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)


async def research_provider(db: AsyncSession, owner: UUID) -> ResearchProvider | None:
    """Metadata only: a person's Brave key wins, and a failed Brave never falls through."""
    try:
        await require_capability_fresh(db, PlatformCapability.WEB_SEARCH)
    except AuthorizationError:
        return None
    service = ConnectorService(db)
    if await service.is_connector_active(owner, ConnectorType.BRAVE_SEARCH):
        return "brave"
    if await service.is_connector_active(owner, ConnectorType.SEARXNG):
        return "searxng"
    return None


class _BraveItem(BaseModel):
    """Only the link data consumed from the native client."""

    title: str = Field(description="Provider title")
    url: str = Field(description="Provider address")
    description: str = Field(default="", description="Provider snippet")


class _BraveWeb(BaseModel):
    """Native web-result envelope."""

    results: list[_BraveItem] = Field(default_factory=list, description="Provider links")


class _BraveAnswer(BaseModel):
    """Native result with an optional web section."""

    web: _BraveWeb | None = Field(default=None, description="Absent when no links were found")


async def _links(
    owner: UUID, language: str, query: str, provider: ResearchProvider, key: str | None
) -> list[WebLink]:
    """Native clients own transport policy; neither credentials nor sessions span another read."""
    if provider == "searxng":
        return await search_instance(
            query, user_id=owner, language=language, count=TRAINING_RESEARCH_SOURCES_MAX
        )
    if key is None:
        raise ValueError("training_search_credentials_unavailable")
    client = BraveSearchClient(api_key=key, user_id=owner, language=language)
    try:
        answer = _BraveAnswer.model_validate(
            await client.search_or_raise(query, count=TRAINING_RESEARCH_SOURCES_MAX)
        )
        return (
            [WebLink(item.title, item.url, item.description, "") for item in answer.web.results]
            if answer.web
            else []
        )
    finally:
        await client.close()


def _sources(links: list[WebLink]) -> list[ResearchSource]:
    """Keep the provider's order and safe URLs, with bounded plain-text excerpts."""
    sources: list[ResearchSource] = []
    for link in links[:TRAINING_RESEARCH_SOURCES_MAX]:
        try:
            sources.append(
                ResearchSource.model_validate(
                    {
                        "title": html_to_text(link.title).strip()[
                            :TRAINING_RESEARCH_TITLE_MAX_CHARS
                        ],
                        "url": link.url,
                        "excerpt": html_to_text(link.excerpt).strip()[
                            :TRAINING_RESEARCH_EXCERPT_MAX_CHARS
                        ],
                    }
                )
            )
        except ValidationError:
            logger.debug("training_search_source_unreadable")
    return sources


async def search_public(
    intent: SearchIntent, *, owner: UUID, language: str, run_id: str
) -> ResearchResult:
    """Read one public query, state actual failure and file the capability consultation."""
    if intent.query is None:
        return ResearchResult(status="not_needed", query=None, provider=None)
    async with get_db_context() as db:
        provider = await research_provider(db, owner)
        credentials = (
            await ConnectorService(db).get_api_key_credentials(owner, ConnectorType.BRAVE_SEARCH)
            if provider == "brave"
            else None
        )
        key = credentials.api_key if credentials else None
    if provider is None:
        return ResearchResult(status="unavailable", query=intent.query, provider=None)
    started = perf_counter()
    failed = True
    async with consultation_collector(run_id):
        try:
            async with asyncio.timeout(research_network_seconds()):
                links = await _links(owner, language, intent.query, provider, key)
            sources = _sources(links)
            if links and not sources:
                return ResearchResult(status="unavailable", query=intent.query, provider=provider)
            failed = False
            return ResearchResult(
                status="used" if sources else "empty",
                query=intent.query,
                provider=provider,
                sources=sources,
            )
        except Exception as error:
            logger.warning(
                "training_search_failed", provider=provider, error_type=type(error).__name__
            )
            return ResearchResult(status="unavailable", query=intent.query, provider=provider)
        finally:
            record_surface_consultations(
                surface="training",
                user_id=owner,
                run_id=run_id,
                opened=[provider],
                failed=[provider] if failed else [],
                duration_ms=int((perf_counter() - started) * 1000),
            )
