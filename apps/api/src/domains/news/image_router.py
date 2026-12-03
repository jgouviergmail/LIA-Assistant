"""An image URL names owned immutable evidence, never an arbitrary network target."""

from uuid import UUID

from fastapi import APIRouter, Depends, Response

from src.core.constants import RATE_LIMIT_NEWS_IMAGES_PER_MINUTE
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.news.api_access import NewsUser, reader_context
from src.domains.news.images import read_news_image
from src.domains.news.translation.schemas import NewsContentRef
from src.infrastructure.rate_limiting.user_limiter import create_user_rate_limiter

image_rate = create_user_rate_limiter(
    "news_image",
    RATE_LIMIT_NEWS_IMAGES_PER_MINUTE,
    authenticate=get_current_active_session_for_stream,
)
router = APIRouter(prefix="/news", tags=["News illustrations"], dependencies=[Depends(image_rate)])


def _response(data: bytes) -> Response:
    """Do not let browser disk caches retain private account media after a logout."""
    return Response(
        data,
        media_type="image/webp",
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'none'",
        },
    )


@router.get("/articles/{article_id}/image", response_class=Response)
async def article_image(article_id: UUID, revision_id: UUID, user: NewsUser) -> Response:
    """Serve one authorized revision's declared illustration."""
    return _response(
        await read_news_image(
            reader_context(user), NewsContentRef(article_id=article_id, revision_id=revision_id)
        )
    )


@router.get("/saved/{saved_id}/image", response_class=Response)
async def saved_image(saved_id: UUID, user: NewsUser) -> Response:
    """A retained image reference remains its owner's after unsubscribe."""
    return _response(await read_news_image(reader_context(user), NewsContentRef(saved_id=saved_id)))
