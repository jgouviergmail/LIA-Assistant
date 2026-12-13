"""Who the account owner is, read from what the account holds (ADR-412).

The one reader of :class:`~src.infrastructure.owner_identity.OwnerIdentity`: the name
the person gave and the address they sign in with, the address of every account they
connected (each OAuth grant's, each Apple connector's Apple ID), and the phone number the
settings declare with whether LIA verified it — never a provider call.

It reads the ``users``, ``connectors`` and ``telephony`` contexts, so it lives outside all
of them, as ``personalization`` does; the value it returns lives in a module that imports
no model, so a turn's runtime context can carry it. Nothing here is logged above DEBUG
but identifiers (ADR-317).
"""

from __future__ import annotations

from typing import Final
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security.utils import decrypt_data
from src.domains.connectors.models import Connector, ConnectorType, OAuthGrant
from src.domains.connectors.schemas import AppleCredentials
from src.domains.telephony.number_state import phone_number_from
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context
from src.infrastructure.owner_identity import OwnerIdentity

logger = structlog.get_logger(__name__)

#: The connector types whose account is an Apple ID (no OAuth grant names them).
_APPLE_TYPES: Final = tuple(kind for kind in ConnectorType if kind.is_apple)


async def _account_addresses(db: AsyncSession, user_id: UUID) -> list[str | None]:
    """Every connected account's address: each OAuth grant's, then each Apple ID.

    An account the person disconnected stays theirs: what it sent or received earlier
    still names them.
    """
    grants = await db.scalars(
        select(OAuthGrant.email)
        .where(OAuthGrant.user_id == user_id)
        .order_by(OAuthGrant.created_at, OAuthGrant.id)
    )
    apple = await db.scalars(
        select(Connector.credentials_encrypted)
        .where(Connector.user_id == user_id, Connector.connector_type.in_(_APPLE_TYPES))
        .order_by(Connector.created_at, Connector.id)
    )
    return [*grants.all(), *(_apple_id(encrypted, user_id) for encrypted in apple.all())]


def _apple_id(encrypted: str, user_id: UUID) -> str | None:
    """The Apple ID an Apple connector signs in with, or None when unreadable."""
    try:
        return AppleCredentials.model_validate_json(decrypt_data(encrypted)).apple_id
    except ValueError:
        logger.warning("owner_identity_apple_id_unreadable", user_id=str(user_id))
        return None


async def read_owner_identity(db: AsyncSession, user_id: UUID) -> OwnerIdentity:
    """Read who the person is from what the account holds, on the caller's session.

    It selects its own columns and never the account instance: the caller's session may
    hold that instance with columns expired or never loaded, and touching one would load
    it lazily, which an async session refuses (measured 2026-12-09 on the discussions'
    context store).

    Args:
        db: An open session; nothing is written on it.
        user_id: The account.

    Returns:
        The identity; empty for an account that is unknown, inactive or deleted.
    """
    account = (
        await db.execute(
            select(
                User.full_name,
                User.email,
                User.phone_number_encrypted,
                User.phone_number_verified_at,
            ).where(User.id == user_id, User.is_active.is_(True), User.deleted_at.is_(None))
        )
    ).one_or_none()
    if account is None:
        return OwnerIdentity.empty()
    return OwnerIdentity.build(
        full_name=account.full_name,
        login_email=account.email,
        account_addresses=await _account_addresses(db, user_id),
        phone_number=phone_number_from(account.phone_number_encrypted, user_id=user_id),
        phone_verified=account.phone_number_verified_at is not None,
    )


async def require_owner_identity(user_id: UUID) -> OwnerIdentity:
    """Read who the person is on a short session of its own, or raise.

    For a caller whose work is KEPT under the identity it read: a discussion's evidence
    is interpreted once and reused while the identity's fingerprint stays the same, so a
    read that failed must stop that work — its facts marked as nobody's would be kept as
    the person's reading. The session ends before the caller's next model or provider
    call (ADR-304).

    Args:
        user_id: The account.

    Returns:
        The identity; empty for an account that is unknown, inactive or deleted.

    Raises:
        SQLAlchemyError: The database could not answer.
        OSError: The database could not be reached.
    """
    async with get_db_context() as db:
        return await read_owner_identity(db, user_id)


async def load_owner_identity(user_id: UUID) -> OwnerIdentity:
    """Read who the person is on a short session of its own, closed before returning.

    For callers holding no session whose work is not kept under the identity: a turn's
    prompts, a notification's words. A database that cannot answer leaves the caller
    knowing nothing of the person, said in the log, rather than failing what it serves:
    the model is then told less, as an account that states nothing. Work kept under the
    identity reads through :func:`require_owner_identity` instead.

    Args:
        user_id: The account.

    Returns:
        The identity, or the empty one when it could not be read.
    """
    try:
        return await require_owner_identity(user_id)
    except (SQLAlchemyError, OSError) as exc:
        logger.warning(
            "owner_identity_read_failed", user_id=str(user_id), error_type=type(exc).__name__
        )
        return OwnerIdentity.empty()


__all__ = ["load_owner_identity", "read_owner_identity", "require_owner_identity"]
