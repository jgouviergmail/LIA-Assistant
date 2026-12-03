"""Owner-authorized, cached illustrations through the pinned public-reader boundary."""

import asyncio
import base64
import hashlib
from typing import NoReturn

import structlog
from redis.exceptions import RedisError

from src.core.config import settings
from src.core.constants import (
    NEWS_IMAGE_CACHE_TTL_SECONDS,
    NEWS_IMAGE_EDGE,
    NEWS_IMAGE_ENCODED_MAX_BYTES,
    NEWS_IMAGE_MAX_BYTES,
    NEWS_IMAGE_MAX_PIXELS,
    NEWS_IMAGE_MISS_TTL_SECONDS,
    NEWS_IMAGE_QUALITY,
    NEWS_USER_AGENT,
    PUBLIC_PICTURE_WAIT_SECONDS,
    REDIS_KEY_NEWS_IMAGE_PREFIX,
)
from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.feature_switches.guard import require_capability_fresh
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.news.errors import NewsError, refuse
from src.domains.news.robots import news_robots
from src.domains.news.translation.evidence import read_source
from src.domains.news.translation.schemas import NewsContentRef, NewsReadContext
from src.domains.news.translation.service import known_body
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.database.session import get_db_context
from src.infrastructure.utils.pinned_transport import PinnedAsyncClient
from src.infrastructure.utils.single_flight import run_single_flight
from src.infrastructure.web_content.fetch import FetchOutcome, fetch_public
from src.infrastructure.web_content.pictures import PictureBusy, PictureRefusal, safe_picture

logger = structlog.get_logger(__name__)


def _no_picture() -> NoReturn:
    """Say that this article has no picture to show: an ordinary answer, never an incident.

    The page draws its neutral cover; the record names no picture, or the publisher's could
    not be read (refused by its robots, too large, not a picture). Logged as information:
    a source's backlog of pictureless articles once filled the warnings (2026-12-02).
    """
    refuse(NewsError.NOT_FOUND, 404, log_level="info")


async def _reference(context: NewsReadContext, ref: NewsContentRef) -> str:
    """Authorize before reading any cache; the detached reference carries no held session."""
    async with get_db_context() as db:
        source = await read_source(db, context, ref)
        source = await known_body(db, context, ref, source)
    if not source.images:
        _no_picture()
    return source.images[0].url


async def _fetch_picture(url: str) -> bytes | None:
    """A bounded decode never executes on the event loop, and every redirect asks robots again."""
    try:
        async with asyncio.timeout(settings.news_collection_timeout_seconds):
            async with PinnedAsyncClient(timeout=settings.news_http_timeout_seconds) as client:
                robots = news_robots()

                async def allowed(hop: str) -> bool:
                    return await robots.allows(client, hop)

                response = await fetch_public(
                    client,
                    url,
                    max_bytes=NEWS_IMAGE_MAX_BYTES,
                    user_agent=NEWS_USER_AGENT,
                    may_fetch=allowed,
                )
            if response.outcome != FetchOutcome.OK:
                if response.outcome == FetchOutcome.NETWORK_ERROR or (
                    response.status is not None
                    and (response.status == 429 or response.status >= 500)
                ):
                    refuse(NewsError.BUSY, 503)
                return None
            data = await asyncio.to_thread(
                safe_picture,
                response.content,
                max_pixels=NEWS_IMAGE_MAX_PIXELS,
                edge=NEWS_IMAGE_EDGE,
                quality=NEWS_IMAGE_QUALITY,
                wait_seconds=PUBLIC_PICTURE_WAIT_SECONDS,
            )
            return data if len(data) <= NEWS_IMAGE_ENCODED_MAX_BYTES else None
    except TimeoutError, PictureBusy:
        refuse(NewsError.BUSY, 503)
    except PictureRefusal:
        return None


async def read_news_image(context: NewsReadContext, ref: NewsContentRef) -> bytes:
    """Serve a safe static raster, never a publisher URL, SVG or source-language caption."""
    url = await _reference(context, ref)
    identity = hashlib.sha256(f"{ref.model_dump_json()}:{url}".encode()).hexdigest()
    key = f"{REDIS_KEY_NEWS_IMAGE_PREFIX}:{context.owner}:{identity}"

    async def build() -> bytes | None:
        try:
            cache = await get_redis_cache()
            cached = await cache.get(key)
            if isinstance(cached, str):
                try:
                    return base64.b64decode(decrypt_data(cached), validate=True) or None
                except ValueError:
                    await cache.delete(key)
                    logger.warning("news_image_cache_invalid")
            # Disabling collection/enrichment keeps existing cached pictures, but causes no egress.
            async with get_db_context() as db:
                await require_capability_fresh(db, PlatformCapability.NEWS)
            picture = await _fetch_picture(url)
            # Deletion or subscription replacement during the wait revokes publication too.
            if await _reference(context, ref) != url:
                return None
            async with get_db_context() as db:
                await require_capability_fresh(db, PlatformCapability.NEWS)
            ttl = NEWS_IMAGE_CACHE_TTL_SECONDS if picture else NEWS_IMAGE_MISS_TTL_SECONDS
            await cache.set(key, encrypt_data(base64.b64encode(picture or b"").decode()), ex=ttl)
            return picture
        except RedisError:
            logger.warning("news_image_cache_unavailable")
            refuse(NewsError.BUSY, 503)

    result = (await run_single_flight(key, build)).value
    # A joiner authorizes again after waiting; an owner's successful build grants it nothing.
    await _reference(context, ref)
    if result is None:
        _no_picture()
    return result
