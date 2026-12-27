"""Prepare manual assistance exclusively from the same localized reader the person sees."""

from urllib.parse import urlsplit

from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.news.ai.requests import NewsAssistCommand
from src.domains.news.ai.schemas import (
    NewsAssistKind,
    NewsAssistSnapshot,
    NewsEvidence,
    NewsEvidenceArticle,
)
from src.domains.news.article_service import read_news_article
from src.domains.news.errors import NewsError, refuse
from src.domains.news.translation.evidence import figure_marks
from src.domains.news.translation.schemas import NewsReadContext
from src.domains.personalities.service import PersonalityService
from src.infrastructure.web_content.html import NewsBlock


def site_of(address: str | None) -> str | None:
    """A public address's host, as a reader names a site: lower case, without `www.`.

    Args:
        address: A page's address, or None when the record names none.

    Returns:
        The host, or None when the address holds none.
    """
    if not address:
        return None
    try:
        host = urlsplit(address).hostname
    except ValueError:
        return None
    return host.lower().removeprefix("www.") if host else None


async def manual_evidence(
    db: AsyncSession, context: NewsReadContext, command: NewsAssistCommand
) -> NewsAssistSnapshot:
    """A bounded explicit selection; unavailable words require the separate preparation act."""
    articles: list[NewsEvidenceArticle] = []
    for index, ref in enumerate(command.refs, start=1):
        view = await read_news_article(db, context, ref)
        body = view.metadata if command.scope == "preview" else view.body
        if body is None:
            refuse(NewsError.CONTENT_UNAVAILABLE, 409)
        content = (
            ((NewsBlock("news_preview", "paragraph", body.preview),) if body.preview else ())
            if command.scope == "preview"
            else body.blocks
        )
        if not content:
            refuse(NewsError.CONTENT_UNAVAILABLE, 409)
        blocks = (
            *((NewsBlock("news_title", "heading", body.title),) if body.title else ()),
            *content,
        )
        articles.append(
            NewsEvidenceArticle(
                id=index,
                ref=ref,
                title=body.title or "",
                source_label=view.source_label,
                published_at=view.published_at,
                scope=(
                    "preview"
                    if command.scope == "preview"
                    else "full" if body.content_kind == "full" else "excerpt"
                ),
                blocks=blocks,
                marks=figure_marks(body, blocks),
                has_image=view.has_image,
                site=site_of(view.source_url),
            )
        )
    style = None
    if command.action in (NewsAssistKind.EXPLAIN, NewsAssistKind.QUESTION):
        style = await PersonalityService(db).get_prompt_instruction_for_user(context.owner)
    return NewsAssistSnapshot(
        action=command.action,
        evidence=NewsEvidence(
            language=context.language, documents=tuple(articles), total=len(articles)
        ),
        question=command.question,
        preferences_version=0,
        personality=style,
    )
