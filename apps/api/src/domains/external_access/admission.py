"""Whether a device's request is admitted: its key's and its account's rates, then the ceilings.

Three sliding windows, each one ``RedisRateLimiter.acquire`` that fails CLOSED: a door any
script can reach admits nothing it cannot count, and says so with a 503 and a ``Retry-After``.
Then the account's and the instance's spend ceilings answer through the one verdict every door
gives (``raise_for_blocked_verdict``), before any turn starts.
"""

from __future__ import annotations

from typing import Final

import structlog
from fastapi import status
from redis.exceptions import RedisError

from src.core.config import settings
from src.core.constants import REDIS_KEY_EXTERNAL_ACCESS_PREFIX
from src.domains.external_access import errors
from src.domains.external_access.principal import AudioDirectPrincipal, ExternalPrincipal
from src.domains.usage_limits.enforcement import raise_for_blocked_verdict
from src.domains.usage_limits.service import UsageLimitService
from src.infrastructure.rate_limiting.redis_limiter import get_rate_limiter

logger = structlog.get_logger(__name__)

_MINUTE: Final = 60
_DAY: Final = 86_400
#: How long a device waits before asking again when the counting store cannot be read.
_UNAVAILABLE_RETRY_SECONDS: Final = 60
#: The layer named in the ceilings' enforcement metric.
_LAYER: Final = "external_access"


def _buckets(
    principal: ExternalPrincipal | AudioDirectPrincipal,
) -> tuple[tuple[str, int, int], ...]:
    """The windows a request counts in: key per minute, key per day, account per minute.

    The account's window is shared by every key of the account, of either kind.
    """
    prefix = f"{REDIS_KEY_EXTERNAL_ACCESS_PREFIX}:rate"
    return (
        (
            f"{prefix}:key:{principal.grant_id}:m",
            settings.external_access_requests_per_minute_per_key,
            _MINUTE,
        ),
        (
            f"{prefix}:key:{principal.grant_id}:d",
            settings.external_access_requests_per_day_per_key,
            _DAY,
        ),
        (
            f"{prefix}:user:{principal.user_id}:m",
            settings.external_access_requests_per_minute_per_user,
            _MINUTE,
        ),
    )


async def require_external_admission(
    principal: ExternalPrincipal | AudioDirectPrincipal, *, spends: bool = True
) -> None:
    """Admit one request, or refuse it before anything runs.

    Args:
        principal: Who calls, as the key said: an API key, or an Audio Direct key opening a
            Live session (spec 2026-12-15 § 5.5).
        spends: Whether the request may start a turn; observing or stopping one spends
            nothing, so the spend ceilings never keep a device from reading its answer.

    Raises:
        BaseAPIException: 429 ``external_access_rate_limited`` with ``Retry-After``; 503
            ``external_access_admission_unavailable`` when the counting store cannot be read.
        UsageLimitExceededError: The account's or the instance's ceiling is reached.
    """
    for key, limit, window in _buckets(principal):
        try:
            limiter = await get_rate_limiter()
            allowed = await limiter.acquire(key, limit, window, fail_open=False)
        except RedisError as error:
            logger.warning(
                "external_access_admission_unavailable",
                user_id=str(principal.user_id),
                error_type=type(error).__name__,
            )
            errors.raise_external_access_refused(
                errors.ADMISSION_UNAVAILABLE,
                status.HTTP_503_SERVICE_UNAVAILABLE,
                headers={"Retry-After": str(_UNAVAILABLE_RETRY_SECONDS)},
            )
        if not allowed:
            errors.raise_external_access_refused(
                errors.RATE_LIMITED,
                status.HTTP_429_TOO_MANY_REQUESTS,
                headers={"Retry-After": str(window)},
                limit=limit,
                window_seconds=window,
            )
    if not spends:
        return
    verdict = await UsageLimitService.check_user_allowed(principal.user_id)
    if not verdict.allowed:
        raise_for_blocked_verdict(verdict, layer=_LAYER)
