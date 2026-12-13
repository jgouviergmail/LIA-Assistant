"""The life of an external-access key: made, rotated, changed, revoked.

Every write locks the account first (``lock_active_owner``), checks the operator's capability
where it adds or widens something, and commits once. The secret is shown once, in the answer of
the request that made or rotated it; only its SHA-256 digest is stored.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

import structlog
from fastapi import status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import EXTERNAL_ACCESS_SECRET_PREFIX, EXTERNAL_ACCESS_SECRET_SHOWN_CHARS
from src.core.security.bearer_tokens import hash_token
from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.external_access import errors
from src.domains.external_access.models import ExternalAccessGrant, ExternalAccessToken
from src.domains.external_access.repository import ExternalAccessRepository
from src.domains.external_access.schemas import KeyView
from src.domains.external_access.vocabulary import (
    AccessLevel,
    CredentialKind,
    TokenKind,
)
from src.domains.feature_switches.guard import require_capability_fresh
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.ingestion.authority import lock_active_owner
from src.infrastructure.observability.metrics_external_access import external_access_keys_total

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class IssuedKey:
    """A key and its secret, returned once."""

    key: KeyView
    secret: str


def _key_view(grant: ExternalAccessGrant, prefix: str) -> KeyView:
    return KeyView(
        id=grant.id,
        label=decrypt_data(grant.label_encrypted),
        prefix=prefix,
        level=AccessLevel(grant.access_level),
        concise_answers=grant.concise_answers,
        created_at=grant.created_at,
        last_used_at=grant.last_used_at,
    )


def _new_secret(db: AsyncSession, owner_id: UUID, grant_id: UUID) -> str:
    raw = EXTERNAL_ACCESS_SECRET_PREFIX + secrets.token_urlsafe(32)
    db.add(
        ExternalAccessToken(
            id=uuid4(),
            user_id=owner_id,
            grant_id=grant_id,
            kind=TokenKind.PERSONAL.value,
            token_hash=hash_token(raw),
            token_prefix=raw[:EXTERNAL_ACCESS_SECRET_SHOWN_CHARS],
        )
    )
    return raw


async def _owned(
    repo: ExternalAccessRepository, owner_id: UUID, key_id: UUID
) -> ExternalAccessGrant:
    grant = await repo.owned_active(owner_id, key_id)
    if grant is None:
        errors.raise_external_access_refused(errors.KEY_UNKNOWN, status.HTTP_404_NOT_FOUND)
    return grant


async def issue_key(
    db: AsyncSession,
    owner_id: UUID,
    *,
    label: str,
    level: AccessLevel,
    concise_answers: bool,
) -> IssuedKey:
    """Make a key and its first secret.

    Args:
        db: The request's session.
        owner_id: The account.
        label: The person's words for the device, already validated.
        level: The key's level; only an offered one is accepted.
        concise_answers: The answer option.

    Returns:
        The key and its secret.
    """
    await lock_active_owner(db, owner_id)
    await require_capability_fresh(db, PlatformCapability.EXTERNAL_ACCESS)
    repo = ExternalAccessRepository(db)
    if await repo.count_active(owner_id) >= settings.external_access_max_keys_per_user:
        errors.raise_external_access_refused(errors.KEY_LIMIT, status.HTTP_409_CONFLICT)
    grant = ExternalAccessGrant(
        id=uuid4(),
        user_id=owner_id,
        kind=CredentialKind.PERSONAL_KEY.value,
        label_encrypted=encrypt_data(label),
        access_level=level.value,
        concise_answers=concise_answers,
    )
    db.add(grant)
    await db.flush()
    secret = _new_secret(db, owner_id, grant.id)
    await db.commit()
    await db.refresh(grant)
    external_access_keys_total.labels(event="issued").inc()
    logger.info("external_access_key_issued", user_id=str(owner_id), key_id=str(grant.id))
    return IssuedKey(
        key=_key_view(grant, secret[:EXTERNAL_ACCESS_SECRET_SHOWN_CHARS]), secret=secret
    )


async def rotate_key(db: AsyncSession, owner_id: UUID, key_id: UUID) -> IssuedKey:
    """Give a key a new secret; the previous one stops at once.

    Args:
        db: The request's session.
        owner_id: The account.
        key_id: The key.

    Returns:
        The key and its new secret.
    """
    await lock_active_owner(db, owner_id)
    await require_capability_fresh(db, PlatformCapability.EXTERNAL_ACCESS)
    repo = ExternalAccessRepository(db)
    grant = await _owned(repo, owner_id, key_id)
    await repo.revoke_tokens(owner_id, grant.id, datetime.now(UTC))
    secret = _new_secret(db, owner_id, grant.id)
    await db.commit()
    await db.refresh(grant)
    external_access_keys_total.labels(event="rotated").inc()
    logger.info("external_access_key_rotated", user_id=str(owner_id), key_id=str(grant.id))
    return IssuedKey(
        key=_key_view(grant, secret[:EXTERNAL_ACCESS_SECRET_SHOWN_CHARS]), secret=secret
    )


async def change_level(
    db: AsyncSession, owner_id: UUID, key_id: UUID, level: AccessLevel
) -> KeyView:
    """Change a key's level; its secret stays.

    Args:
        db: The request's session.
        owner_id: The account.
        key_id: The key.
        level: The new level; only an offered one is accepted.

    Returns:
        The key as it now is.
    """
    await lock_active_owner(db, owner_id)
    await require_capability_fresh(db, PlatformCapability.EXTERNAL_ACCESS)
    view = await _update(db, owner_id, key_id, access_level=level.value)
    external_access_keys_total.labels(event="level_changed").inc()
    return view


async def set_concise_answers(
    db: AsyncSession, owner_id: UUID, key_id: UUID, concise_answers: bool
) -> KeyView:
    """Turn a key's « concise answers » option.

    Args:
        db: The request's session.
        owner_id: The account.
        key_id: The key.
        concise_answers: The option's new state.

    Returns:
        The key as it now is.
    """
    await lock_active_owner(db, owner_id)
    return await _update(db, owner_id, key_id, concise_answers=concise_answers)


async def _update(db: AsyncSession, owner_id: UUID, key_id: UUID, **values: object) -> KeyView:
    repo = ExternalAccessRepository(db)
    grant = await _owned(repo, owner_id, key_id)
    for field, value in values.items():
        setattr(grant, field, value)
    await db.commit()
    return await _view_of(repo, owner_id, key_id)


async def revoke_key(db: AsyncSession, owner_id: UUID, key_id: UUID) -> None:
    """Stop a key and every secret it holds, at once; the rows stay (ADR-280).

    Args:
        db: The request's session.
        owner_id: The account.
        key_id: The key.
    """
    await lock_active_owner(db, owner_id)
    repo = ExternalAccessRepository(db)
    grant = await _owned(repo, owner_id, key_id)
    now = datetime.now(UTC)
    grant.revoked_at = now
    await repo.revoke_tokens(owner_id, grant.id, now)
    await db.commit()
    external_access_keys_total.labels(event="revoked").inc()
    logger.info("external_access_key_revoked", user_id=str(owner_id), key_id=str(key_id))


async def list_keys(db: AsyncSession, owner_id: UUID) -> list[KeyView]:
    """The account's keys that hold, newest first.

    Args:
        db: The request's session.
        owner_id: The account.

    Returns:
        The keys, never a secret or a digest.
    """
    rows = await ExternalAccessRepository(db).active_with_prefix(owner_id)
    return [_key_view(grant, prefix) for grant, prefix in rows]


async def _view_of(repo: ExternalAccessRepository, owner_id: UUID, key_id: UUID) -> KeyView:
    for grant, prefix in await repo.active_with_prefix(owner_id):
        if grant.id == key_id:
            return _key_view(grant, prefix)
    errors.raise_external_access_refused(errors.KEY_UNKNOWN, status.HTTP_404_NOT_FOUND)


__all__ = [
    "IssuedKey",
    "change_level",
    "issue_key",
    "list_keys",
    "revoke_key",
    "rotate_key",
    "set_concise_answers",
]
