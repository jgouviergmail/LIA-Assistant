"""A device's key, read at its door: whose it is, at which level, in which language.

Two doors, one kind of key each: the plain-text door reads an API key (``authenticate_key``),
the Live door an Audio Direct key (``authenticate_audio_key``); each reads the other kind as a
key that never was. The operator's switch is asked first, from its cache, so a closed door reads
nothing. Then one short read joins the secret, its grant and the account, and closes before
anything else runs (ADR-304). A key that is missing, malformed, unknown, revoked or of the other
kind, and an account gone or inactive, all answer the same 401: the refusal says nothing a
stranger could use. The person's switch of the plain-text door answers 403 with its code; the
Live door has no switch of its own (owner decision 2026-12-15): its key is made by the person
and revoked by them.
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
from src.domains.external_access.principal import AudioDirectPrincipal, ExternalPrincipal
from src.domains.external_access.repository import ExternalAccessRepository
from src.domains.external_access.vocabulary import CredentialKind, api_key_level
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
        level=api_key_level(grant.access_level),
        concise_answers=grant.concise_answers,
        language=normalize_language(user.language),
        timezone=user.timezone,
    )


def refuse_key() -> NoReturn:
    """Refuse the request as a key that never was: 401 with the Bearer challenge.

    Raises:
        BaseAPIException: 401 ``external_access_key_refused``, always.
    """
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
        refuse_key()
    async with get_db_context() as db:
        # An Audio Direct key opens the Live door only: here it reads as an unknown key.
        resolved = await ExternalAccessRepository(db).resolve(
            hash_token(raw), CredentialKind.PERSONAL_KEY
        )
        if resolved is None:
            principal, enabled = None, False
        else:
            grant, user = resolved
            principal = _principal_of(grant, user)
            preferences = ExternalAccessPreferences.from_stored(user.external_access_preferences)
            enabled = preferences.enabled
    if principal is None:
        refuse_key()
    if not enabled:
        errors.raise_external_access_refused(errors.DISABLED, status.HTTP_403_FORBIDDEN)
    await stamp_last_used(principal.grant_id)
    return principal


async def authenticate_audio_key(authorization: str | None) -> AudioDirectPrincipal:
    """Read whose Audio Direct key a device opens the Live door with, or refuse.

    The key opens a Live session: the operator's two capabilities, external access and Live, are
    asked before any secret is looked up, as the plain-text door asks its own.

    Args:
        authorization: The ``Authorization`` header (``Bearer lak_…``, or the bare secret).

    Returns:
        The principal: the account, the key, the account's language and timezone.

    Raises:
        BaseAPIException: 403 ``external_access_capability_closed`` (external access or Live
            closed); 401 ``external_access_key_refused``.
    """
    for capability in (PlatformCapability.EXTERNAL_ACCESS, PlatformCapability.LIVE):
        if not await is_capability_enabled(capability):
            errors.raise_external_access_refused(
                errors.CAPABILITY_CLOSED, status.HTTP_403_FORBIDDEN
            )
    raw = extract_token(authorization, prefix=EXTERNAL_ACCESS_SECRET_PREFIX)
    if raw is None:
        refuse_key()
    async with get_db_context() as db:
        resolved = await ExternalAccessRepository(db).resolve(
            hash_token(raw), CredentialKind.AUDIO_DIRECT_KEY
        )
        principal = (
            None
            if resolved is None
            else AudioDirectPrincipal(
                user_id=resolved[1].id,
                grant_id=resolved[0].id,
                language=normalize_language(resolved[1].language),
                timezone=resolved[1].timezone,
            )
        )
    if principal is None:
        refuse_key()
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
