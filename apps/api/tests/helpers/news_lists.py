"""An article and a page as the News lists give them, for the tests standing in for their reader.

A double that carries only the fields its test needed breaks the day a consumer reads one
more, one suite at a time and only where that suite is run (2026-12-25: a routine's watch
stopped on a field the lists had begun to promise). These are the real types, an article
passing through the projection a database row does: a field the lists promise is answered
here, once, for every test that stands in for them.
"""

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from src.core.security.utils import encrypt_data
from src.domains.news.contracts import NewsContentKind
from src.domains.news.projection import NewsProjectionRow, project_item
from src.domains.news.read_schemas import NewsItem, NewsPage
from src.domains.news.translation.schemas import NewsListedPart

#: When an article no test dates was first seen.
SEEN = datetime(2026, 12, 15, 20, tzinfo=UTC)


def listed_article(
    title: str | None,
    source: str = "Le Journal",
    *,
    preview: str | None = "Un chapô.",
    figures_to_check: Sequence[NewsListedPart] = (),
    translation: Literal["ready", "pending", "unavailable"] | None = None,
    published_at: datetime | None = None,
    first_seen_at: datetime = SEEN,
    identity: UUID | None = None,
) -> NewsItem:
    """An article as the lists' one statement gives it.

    Args:
        title: Its title in the reader's language, or None while its words are awaited.
        source: The name of its publication.
        preview: Its lead in the reader's language.
        figures_to_check: The parts holding a figure no check could vouch for.
        translation: Where its words stand; told by the title when left out.
        published_at: The publisher's own instant, if it gave one.
        first_seen_at: When LIA first saw it.
        identity: Its identity, for a test that reads it twice.

    Returns:
        The item, projected as a row of the database is.
    """
    state = translation or ("pending" if title is None else "ready")
    row = NewsProjectionRow(
        id=identity or uuid4(),
        article_id=uuid4(),
        revision_id=uuid4(),
        saved_id=None,
        subscription_id=uuid4(),
        label_encrypted=encrypt_data(source),
        url_encrypted=None,
        public_url=None,
        first_seen_at=first_seen_at,
        published_at=published_at,
        order_at=published_at or first_seen_at,
        source_language="ja",
        content_kind=NewsContentKind.EXCERPT,
        is_read=False,
        state_version=0,
        updated_since_read=False,
        title=title,
        has_source=True,
        has_image=False,
        preview=preview,
        # As the lists' statement answers it: null while nothing is prepared.
        figures_to_check=list(figures_to_check) if state == "ready" else None,
        translation=state,
        categories=None,
        commercial=None,
    )
    return project_item(row, saved=False, categories=True)


def listed_page(*items: NewsItem, total: int | None = None) -> NewsPage:
    """A page of the lists holding these articles.

    Args:
        items: Its articles, in reading order.
        total: The exact count of the selection, when the page shows only a part of it.

    Returns:
        The page, with no continuation.
    """
    return NewsPage(
        language="fr",
        items=items,
        total=len(items) if total is None else total,
        unread=0,
        unsearchable=0,
        untranslatable=0,
        unlabelled=0,
        set_aside=0,
        by_source={},
        by_translation={},
        snapshot_at=SEEN,
        selection_version="double",
        next_cursor=None,
    )
