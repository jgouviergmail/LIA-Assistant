"""A device's key, read at the door: whose it is, at which level, in which language.

The operator's switch is asked first, from its cache, so a closed door reads nothing. Then one
short read joins the secret, its grant and the account, and closes before anything else runs
(ADR-304). A key that is missing, malformed, unknown or revoked, and an account gone or
inactive, all answer the same 401: the refusal says nothing a stranger could use. The person's
own switch answers 403 with its code.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import NoReturn
from uuid import UUID

import structlog
from fastapi import status
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from src.core.constants import (
    EXTERNAL_ACCESS_SECRET_PREFIX,
    EXTERNAL_ACCESS_STAMP_INTERVAL_SECONDS,
    REDIS_KEY_EXTERNAL_ACCESS_PREFIX,
)
from src.core.i18n import normalize_language
from src.core.security.bearer_tokens import extract_token, hash_token
from src.domains.external_access import errors
from src.domains.external_access.models import ExternalAccessGrant
from src.domains.external_access.preferences import ExternalAccessPreferences
from src.domains.external_access.principal import ExternalPrincipal
from src.domains.external_access.repository import ExternalAccessRepository
from src.domains.external_access.vocabulary import AccessLevel, CredentialKind
from src.domains.feature_switches.registry import PlatformCapability, is_capability_enabled
from src.domains.users.models import User
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)

#: The challenge a refused key answers with (RFC 6750).
_CHALLENGE = {"WWW-Authenticate": "Bearer"}


def _principal_of(grant: ExternalAccessGrant, user: User) -> ExternalPrincipal:
    return ExternalPrincipal(
        user_id=user.id,
        grant_id=grant.id,
        kind=CredentialKind(grant.kind),
        level=AccessLevel(grant.access_level),
        concise_answers=grant.concise_answers,
        language=normalize_language(user.language),
        timezone=user.timezone,
    )


def _refuse_key() -> NoReturn:
    errors.raise_external_access_refused(
        errors.KEY_REFUSED, status.HTTP_401_UNAUTHORIZED, headers=_CHALLENGE
    )


async def authenticate_key(authorization: str | None) -> ExternalPrincipal:
    """Read who a device calls as, or refuse.

    Args:
        authorization: The ``Authorization`` header (``Bearer lak_…``, or the bare secret).

    Returns:
        The principal: the account, the key, its level and option, the account's language and
        timezone.

    Raises:
        BaseAPIException: 403 ``external_access_capability_closed`` or
            ``external_access_disabled``; 401 ``external_access_key_refused``.
    """
    if not await is_capability_enabled(PlatformCapability.EXTERNAL_ACCESS):
        errors.raise_external_access_refused(errors.CAPABILITY_CLOSED, status.HTTP_403_FORBIDDEN)
    raw = extract_token(authorization, prefix=EXTERNAL_ACCESS_SECRET_PREFIX)
    if raw is None:
        _refuse_key()
    async with get_db_context() as db:
        resolved = await ExternalAccessRepository(db).resolve(hash_token(raw))
        if resolved is None:
            principal, enabled = None, False
        else:
            grant, user = resolved
            principal = _principal_of(grant, user)
            preferences = ExternalAccessPreferences.from_stored(user.external_access_preferences)
            enabled = preferences.enabled
    if principal is None:
        _refuse_key()
    if not enabled:
        errors.raise_external_access_refused(errors.DISABLED, status.HTTP_403_FORBIDDEN)
    await stamp_last_used(principal.grant_id)
    return principal


async def stamp_last_used(grant_id: UUID) -> None:
    """Note that a key was used, at most once per interval; never fails the request.

    Args:
        grant_id: The key's grant.
    """
    marker = f"{REDIS_KEY_EXTERNAL_ACCESS_PREFIX}:stamp:{grant_id}"
    try:
        redis = await get_redis_cache()
        first = await redis.set(marker, "1", nx=True, ex=EXTERNAL_ACCESS_STAMP_INTERVAL_SECONDS)
        if not first:
            return
        async with get_db_context() as db:
            await ExternalAccessRepository(db).stamp_used(grant_id, datetime.now(UTC))
    except (RedisError, SQLAlchemyError, OSError) as error:
        # The stamp is a convenience of the settings list, never a condition of the request.
        logger.warning(
            "external_access_stamp_failed",
            grant_id=str(grant_id),
            error_type=type(error).__name__,
        )
