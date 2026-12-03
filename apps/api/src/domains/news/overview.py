"""Passive owned News overview, shared by the home and other local readers."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.i18n import normalize_language
from src.domains.news.ai.history import read_feed_brief
from src.domains.news.ai.requests import NewsAssistView
from src.domains.news.contracts import NewsSourceState
from src.domains.news.models import NewsSource, NewsSubscription
from src.domains.news.preferences import NewsPreferencesService
from src.domains.news.queries import read_news_preview
from src.domains.news.read_schemas import NewsPage
from src.domains.news.translation.schemas import NewsContentRef, NewsReadContext


class NewsSourcesOverview(BaseModel):
    """Collection observations; absence, failure and a person's pause stay distinct."""

    model_config = ConfigDict(frozen=True)
    total: int = Field(ge=0, description="Exact number of owned subscriptions.")
    paused: int = Field(ge=0, description="Subscriptions explicitly paused by the account.")
    unavailable: int = Field(ge=0, description="Sources whose last collection was not complete.")
    unread: int = Field(ge=0, description="Sources with no completed collection yet.")
    last_success_at: datetime | None = Field(description="Most recent actual collection success.")


class NewsBriefPoint(BaseModel):
    """One point of the brief, and the article whose picture a preview draws beside it."""

    model_config = ConfigDict(frozen=True)
    text: str = Field(description="The point, as plain text.")
    ref: NewsContentRef | None = Field(
        description="The first article the point quotes: the one it opens, and illustrates it."
    )
    has_image: bool = Field(
        description="Whether that article declared an illustration when the digest read it."
    )


class NewsBrief(BaseModel):
    """The feed's newest written digest, reduced to what a preview shows.

    A preview never carries the passages the digest was written from: the News page holds
    the whole record, its sources and its cost. Each point names the one article that
    illustrates it.
    """

    model_config = ConfigDict(frozen=True)
    language: str = Field(description="Application language the digest was written in.")
    created_at: datetime = Field(description="When the digest was asked.")
    points: tuple[NewsBriefPoint, ...] = Field(description="The digest's points, in order.")


class NewsOverview(BaseModel):
    """Ready-only rows beside exact whole-feed counts; never initiates preparation."""

    model_config = ConfigDict(frozen=True)
    page: NewsPage = Field(description="The canonical localized projection and exact counts.")
    sources: NewsSourcesOverview = Field(description="Owned collection observations.")
    collection: Literal["active", "paused", "manual", "disabled"] = Field(
        description="Account scheduling intent, or operator withdrawal supplied by the caller."
    )
    brief: NewsBrief | None = Field(
        default=None,
        description=(
            "LIA's newest written digest of the feed, when the person switched it on: "
            "a retained record, never produced, retried or billed by this read."
        ),
    )


async def read_news_overview(
    db: AsyncSession, owner: UUID, *, language: str, limit: int, now: datetime
) -> NewsOverview:
    """Read counts, prepared words and health on the caller's short repeatable snapshot.

    Args:
        db: Owned snapshot session, never held over an external request.
        owner: Authenticated account, revalidated by the canonical query.
        language: Requested application language.
        limit: Preview row ceiling, independent of exact whole-feed counts.
        now: Aware snapshot instant.

    Returns:
        Local records only; no source read, model, mutation or job admission occurs.
    """
    page = await read_news_preview(db, owner, language=language, limit=limit, now=now)
    sources = NewsSourcesOverview.model_validate(
        (
            await db.execute(
                select(
                    func.count().label("total"),
                    func.count().filter(NewsSubscription.paused.is_(True)).label("paused"),
                    func.count().filter(NewsSource.state == NewsSourceState.UNREAD).label("unread"),
                    func.count()
                    .filter(
                        NewsSource.state.not_in(
                            (NewsSourceState.UNREAD, NewsSourceState.HEALTHY, NewsSourceState.EMPTY)
                        )
                    )
                    .label("unavailable"),
                    func.max(NewsSource.last_success_at).label("last_success_at"),
                )
                .select_from(NewsSubscription)
                .join(NewsSource, NewsSource.id == NewsSubscription.source_id)
                .where(
                    NewsSubscription.user_id == owner,
                    (NewsSource.user_id == owner) | NewsSource.user_id.is_(None),
                )
            )
        )
        .mappings()
        .one()
    )
    preferences = await NewsPreferencesService(db).read_preferences(owner)
    collection: Literal["active", "paused", "manual"] = "active"
    if not preferences.enabled or sources.paused == sources.total:
        collection = "paused"
    elif preferences.frequency_minutes is None:
        collection = "manual"
    written = await read_feed_brief(db, NewsReadContext(owner, normalize_language(language)))
    return NewsOverview(
        page=page,
        sources=sources,
        collection=collection,
        brief=_brief(written) if written is not None else None,
    )


def _brief(written: NewsAssistView) -> NewsBrief | None:
    """Reduce a written digest to its points, each with the article that illustrates it.

    Args:
        written: The digest and the evidence it was written from.

    Returns:
        The brief, or None when the digest holds no point.
    """
    if written.answer is None or not written.answer.points:
        return None
    articles = {article.id: article for article in written.sources}
    points: list[NewsBriefPoint] = []
    for point in written.answer.points:
        article = articles.get(point.quotes[0].article) if point.quotes else None
        points.append(
            NewsBriefPoint(
                text=point.text,
                ref=article.ref if article is not None else None,
                has_image=article is not None and article.has_image,
            )
        )
    return NewsBrief(language=written.language, created_at=written.created_at, points=tuple(points))
