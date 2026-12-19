"""The life of an external-access key: made, rotated, changed, revoked.

Two kinds of key live here: the API key of the plain-text door, with its level and its answer
option, and the Audio Direct key of the Live door, with neither (spec 2026-12-15 § 5.1). Each
kind is made, rotated, revoked and listed by its own functions, on one shared path: a key of the
other kind reads as one that never was (404).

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
from src.domains.external_access.audio_schemas import AudioKeyView
from src.domains.external_access.models import ExternalAccessGrant, ExternalAccessToken
from src.domains.external_access.repository import ExternalAccessRepository
from src.domains.external_access.schemas import KeyView
from src.domains.external_access.vocabulary import (
    AccessLevel,
    CredentialKind,
    TokenKind,
    api_key_level,
)
from src.domains.feature_switches.guard import require_capability_fresh
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.ingestion.authority import lock_active_owner
from src.infrastructure.observability.metrics_external_access import external_access_keys_total

logger = structlog.get_logger(__name__)

_API = CredentialKind.PERSONAL_KEY
_AUDIO = CredentialKind.AUDIO_DIRECT_KEY


@dataclass(frozen=True, slots=True)
class IssuedKey:
    """An API key and its secret, returned once."""

    key: KeyView
    secret: str


@dataclass(frozen=True, slots=True)
class IssuedAudioKey:
    """An Audio Direct key and its secret, returned once."""

    key: AudioKeyView
    secret: str


def _key_view(grant: ExternalAccessGrant, prefix: str) -> KeyView:
    return KeyView(
        id=grant.id,
        label=decrypt_data(grant.label_encrypted),
        prefix=prefix,
        level=api_key_level(grant.access_level),
        concise_answers=grant.concise_answers,
        created_at=grant.created_at,
        last_used_at=grant.last_used_at,
    )


def _audio_key_view(grant: ExternalAccessGrant, prefix: str) -> AudioKeyView:
    return AudioKeyView(
        id=grant.id,
        label=decrypt_data(grant.label_encrypted),
        prefix=prefix,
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
    repo: ExternalAccessRepository, owner_id: UUID, key_id: UUID, kind: CredentialKind
) -> ExternalAccessGrant:
    grant = await repo.owned_active(owner_id, key_id, kind)
    if grant is None:
        errors.raise_external_access_refused(errors.KEY_UNKNOWN, status.HTTP_404_NOT_FOUND)
    return grant


async def _issue(
    db: AsyncSession,
    owner_id: UUID,
    kind: CredentialKind,
    *,
    label: str,
    level: AccessLevel | None,
    concise_answers: bool,
) -> tuple[ExternalAccessGrant, str]:
    """Make a key of a kind and its first secret, within the kind's ceiling."""
    await lock_active_owner(db, owner_id)
    await require_capability_fresh(db, PlatformCapability.EXTERNAL_ACCESS)
    repo = ExternalAccessRepository(db)
    if await repo.count_active(owner_id, kind) >= settings.external_access_max_keys_per_user:
        errors.raise_external_access_refused(errors.KEY_LIMIT, status.HTTP_409_CONFLICT)
    grant = ExternalAccessGrant(
        id=uuid4(),
        user_id=owner_id,
        kind=kind.value,
        label_encrypted=encrypt_data(label),
        access_level=level.value if level is not None else None,
        concise_answers=concise_answers,
    )
    db.add(grant)
    await db.flush()
    secret = _new_secret(db, owner_id, grant.id)
    await db.commit()
    await db.refresh(grant)
    external_access_keys_total.labels(event="issued").inc()
    logger.info(
        "external_access_key_issued",
        user_id=str(owner_id),
        key_id=str(grant.id),
        kind=kind.value,
    )
    return grant, secret


async def _rotate(
    db: AsyncSession, owner_id: UUID, key_id: UUID, kind: CredentialKind
) -> tuple[ExternalAccessGrant, str]:
    """Give a key of a kind a new secret; the previous one stops at once."""
    await lock_active_owner(db, owner_id)
    await require_capability_fresh(db, PlatformCapability.EXTERNAL_ACCESS)
    repo = ExternalAccessRepository(db)
    grant = await _owned(repo, owner_id, key_id, kind)
    await repo.revoke_tokens(owner_id, grant.id, datetime.now(UTC))
    secret = _new_secret(db, owner_id, grant.id)
    await db.commit()
    await db.refresh(grant)
    external_access_keys_total.labels(event="rotated").inc()
    logger.info(
        "external_access_key_rotated",
        user_id=str(owner_id),
        key_id=str(grant.id),
        kind=kind.value,
    )
    return grant, secret


async def _revoke(db: AsyncSession, owner_id: UUID, key_id: UUID, kind: CredentialKind) -> None:
    """Stop a key of a kind and every secret it holds, at once; the rows stay (ADR-280)."""
    await lock_active_owner(db, owner_id)
    repo = ExternalAccessRepository(db)
    grant = await _owned(repo, owner_id, key_id, kind)
    now = datetime.now(UTC)
    grant.revoked_at = now
    await repo.revoke_tokens(owner_id, grant.id, now)
    await db.commit()
    external_access_keys_total.labels(event="revoked").inc()
    logger.info(
        "external_access_key_revoked",
        user_id=str(owner_id),
        key_id=str(key_id),
        kind=kind.value,
    )


# --- API keys (the plain-text door) -----------------------------------------------------------


async def issue_key(
    db: AsyncSession,
    owner_id: UUID,
    *,
    label: str,
    level: AccessLevel,
    concise_answers: bool,
) -> IssuedKey:
    """Make an API key and its first secret.

    Args:
        db: The request's session.
        owner_id: The account.
        label: The person's words for the device, already validated.
        level: The key's level.
        concise_answers: The answer option.

    Returns:
        The key and its secret.
    """
    grant, secret = await _issue(
        db, owner_id, _API, label=label, level=level, concise_answers=concise_answers
    )
    return IssuedKey(
        key=_key_view(grant, secret[:EXTERNAL_ACCESS_SECRET_SHOWN_CHARS]), secret=secret
    )


async def rotate_key(db: AsyncSession, owner_id: UUID, key_id: UUID) -> IssuedKey:
    """Give an API key a new secret; the previous one stops at once.

    Args:
        db: The request's session.
        owner_id: The account.
        key_id: The key.

    Returns:
        The key and its new secret.
    """
    grant, secret = await _rotate(db, owner_id, key_id, _API)
    return IssuedKey(
        key=_key_view(grant, secret[:EXTERNAL_ACCESS_SECRET_SHOWN_CHARS]), secret=secret
    )


async def change_level(
    db: AsyncSession, owner_id: UUID, key_id: UUID, level: AccessLevel
) -> KeyView:
    """Change an API key's level; its secret stays.

    Args:
        db: The request's session.
        owner_id: The account.
        key_id: The key.
        level: The new level.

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
    """Turn an API key's « concise answers » option.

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
    grant = await _owned(repo, owner_id, key_id, _API)
    for field, value in values.items():
        setattr(grant, field, value)
    await db.commit()
    return await _view_of(repo, owner_id, key_id)


async def revoke_key(db: AsyncSession, owner_id: UUID, key_id: UUID) -> None:
    """Stop an API key and every secret it holds, at once; the rows stay (ADR-280).

    Args:
        db: The request's session.
        owner_id: The account.
        key_id: The key.
    """
    await _revoke(db, owner_id, key_id, _API)


async def list_keys(db: AsyncSession, owner_id: UUID) -> list[KeyView]:
    """The account's API keys that hold, newest first.

    Args:
        db: The request's session.
        owner_id: The account.

    Returns:
        The keys, never a secret or a digest.
    """
    rows = await ExternalAccessRepository(db).active_with_prefix(owner_id, _API)
    return [_key_view(grant, prefix) for grant, prefix in rows]


async def _view_of(repo: ExternalAccessRepository, owner_id: UUID, key_id: UUID) -> KeyView:
    for grant, prefix in await repo.active_with_prefix(owner_id, _API):
        if grant.id == key_id:
            return _key_view(grant, prefix)
    errors.raise_external_access_refused(errors.KEY_UNKNOWN, status.HTTP_404_NOT_FOUND)


# --- Audio Direct keys (the Live door) --------------------------------------------------------


async def issue_audio_key(db: AsyncSession, owner_id: UUID, *, label: str) -> IssuedAudioKey:
    """Make an Audio Direct key and its first secret: a name, nothing else.

    Args:
        db: The request's session.
        owner_id: The account.
        label: The person's words for the device, already validated.

    Returns:
        The key and its secret.
    """
    grant, secret = await _issue(
        db, owner_id, _AUDIO, label=label, level=None, concise_answers=False
    )
    return IssuedAudioKey(
        key=_audio_key_view(grant, secret[:EXTERNAL_ACCESS_SECRET_SHOWN_CHARS]), secret=secret
    )


async def rotate_audio_key(db: AsyncSession, owner_id: UUID, key_id: UUID) -> IssuedAudioKey:
    """Give an Audio Direct key a new secret; the previous one stops at once.

    Args:
        db: The request's session.
        owner_id: The account.
        key_id: The key.

    Returns:
        The key and its new secret.
    """
    grant, secret = await _rotate(db, owner_id, key_id, _AUDIO)
    return IssuedAudioKey(
        key=_audio_key_view(grant, secret[:EXTERNAL_ACCESS_SECRET_SHOWN_CHARS]), secret=secret
    )


async def revoke_audio_key(db: AsyncSession, owner_id: UUID, key_id: UUID) -> None:
    """Stop an Audio Direct key and every secret it holds, at once; the rows stay (ADR-280).

    Args:
        db: The request's session.
        owner_id: The account.
        key_id: The key.
    """
    await _revoke(db, owner_id, key_id, _AUDIO)


async def list_audio_keys(db: AsyncSession, owner_id: UUID) -> list[AudioKeyView]:
    """The account's Audio Direct keys that hold, newest first.

    Args:
        db: The request's session.
        owner_id: The account.

    Returns:
        The keys, never a secret or a digest.
    """
    rows = await ExternalAccessRepository(db).active_with_prefix(owner_id, _AUDIO)
    return [_audio_key_view(grant, prefix) for grant, prefix in rows]
