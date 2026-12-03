"""Expiring encrypted private answers; Redis confers no execution authority."""

from typing import get_args
from uuid import UUID

import structlog
from pydantic import ValidationError
from redis.exceptions import RedisError

from src.core.constants import MEDIA_AI_RESULT_PREFIX, MEDIA_AI_RESULT_TTL_SECONDS
from src.core.security import decrypt_data, encrypt_data
from src.domains.media.ai.request_schemas import MediaOperation, MediaResult
from src.domains.media.ai.schemas import (
    SearchResponse,
    TonightResponse,
    TranslationResponse,
    WhyResponse,
)
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.startup.errors import StartupCompletenessError

logger = structlog.get_logger(__name__)
_RESULT: dict[MediaOperation, type[MediaResult]] = {
    "tonight": TonightResponse,
    "search": SearchResponse,
    "why": WhyResponse,
    "translate": TranslationResponse,
}


def assert_result_types_complete() -> None:
    """Every operation has one authoritative answer schema before any route is served."""
    if set(_RESULT) != set(get_args(MediaOperation.__value__)):
        raise StartupCompletenessError("Incomplete Media AI result schemas")


assert_result_types_complete()


def result_key(user_id: UUID, request_id: UUID) -> str:
    """The account is the declared USER_CACHE family owner."""
    return f"{MEDIA_AI_RESULT_PREFIX}:{user_id}:{request_id}"


async def keep_result(user_id: UUID, request_id: UUID, result: MediaResult) -> None:
    """Keep the validated response at most one day; a failed write cannot replay it."""
    try:
        await (await get_redis_cache()).set(
            result_key(user_id, request_id),
            encrypt_data(result.model_dump_json()),
            ex=MEDIA_AI_RESULT_TTL_SECONDS,
            nx=True,
        )
    except RedisError as error:
        logger.warning("media_ai_result_write_failed", error_type=type(error).__name__)


async def read_result(
    user_id: UUID, request_id: UUID, operation: MediaOperation
) -> MediaResult | None:
    """An absent, corrupt or inaccessible answer stays absent, never a cache-triggered call."""
    try:
        raw = await (await get_redis_cache()).get(result_key(user_id, request_id))
        if raw is None:
            return None
        return _RESULT[operation].model_validate_json(
            decrypt_data(raw.decode() if isinstance(raw, bytes) else raw)
        )
    except (RedisError, ValueError, ValidationError) as error:
        logger.warning("media_ai_result_read_failed", error_type=type(error).__name__)
        return None
