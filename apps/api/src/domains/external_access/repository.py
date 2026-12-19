"""The keys' queries: every read is scoped to its owner and to a kind of key, every write to its
row. A kind is always named: an API key and an Audio Direct key are never counted, listed,
found or opened as each other (spec 2026-12-15 § 5.1)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.repository import BaseRepository
from src.domains.external_access.models import ExternalAccessGrant, ExternalAccessToken
from src.domains.external_access.vocabulary import CredentialKind
from src.domains.users.models import User


class ExternalAccessRepository(BaseRepository[ExternalAccessGrant]):
    """Grants and their tokens."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, ExternalAccessGrant)

    async def count_active(self, owner_id: UUID, kind: CredentialKind) -> int:
        """Keys of the kind the account holds that still hold.

        Args:
            owner_id: The account.
            kind: The kind of key.

        Returns:
            The exact count.
        """
        stmt = (
            select(func.count())
            .select_from(ExternalAccessGrant)
            .where(
                ExternalAccessGrant.user_id == owner_id,
                ExternalAccessGrant.kind == kind.value,
                ExternalAccessGrant.revoked_at.is_(None),
            )
        )
        return int(await self.db.scalar(stmt) or 0)

    async def owned_active(
        self, owner_id: UUID, key_id: UUID, kind: CredentialKind
    ) -> ExternalAccessGrant | None:
        """One key of the account and of the kind that still holds, locked for the write that
        follows.

        Args:
            owner_id: The account.
            key_id: The key's grant id.
            kind: The kind of key.

        Returns:
            The grant, or None when the account holds no such active key of that kind.
        """
        stmt = (
            select(ExternalAccessGrant)
            .where(
                ExternalAccessGrant.id == key_id,
                ExternalAccessGrant.user_id == owner_id,
                ExternalAccessGrant.kind == kind.value,
                ExternalAccessGrant.revoked_at.is_(None),
            )
            .with_for_update()
        )
        grant: ExternalAccessGrant | None = await self.db.scalar(stmt)
        return grant

    async def active_with_prefix(
        self, owner_id: UUID, kind: CredentialKind
    ) -> list[tuple[ExternalAccessGrant, str]]:
        """The account's keys of the kind that hold, each with its live secret's prefix, newest
        first.

        Args:
            owner_id: The account.
            kind: The kind of key.

        Returns:
            ``(grant, token_prefix)`` pairs, ordered by creation then id.
        """
        stmt = (
            select(ExternalAccessGrant, ExternalAccessToken.token_prefix)
            .join(
                ExternalAccessToken,
                (ExternalAccessToken.grant_id == ExternalAccessGrant.id)
                & (ExternalAccessToken.user_id == ExternalAccessGrant.user_id)
                & ExternalAccessToken.revoked_at.is_(None),
            )
            .where(
                ExternalAccessGrant.user_id == owner_id,
                ExternalAccessGrant.kind == kind.value,
                ExternalAccessGrant.revoked_at.is_(None),
            )
            .order_by(ExternalAccessGrant.created_at.desc(), ExternalAccessGrant.id)
        )
        rows = await self.db.execute(stmt)
        return [(grant, prefix) for grant, prefix in rows.all()]

    async def revoke_tokens(self, owner_id: UUID, grant_id: UUID, now: datetime) -> None:
        """Revoke every live secret of one grant.

        Args:
            owner_id: The account.
            grant_id: The grant.
            now: The revocation instant.
        """
        await self.db.execute(
            update(ExternalAccessToken)
            .where(
                ExternalAccessToken.user_id == owner_id,
                ExternalAccessToken.grant_id == grant_id,
                ExternalAccessToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )

    async def stamp_used(self, grant_id: UUID, now: datetime) -> None:
        """Note when a key that still holds was last used.

        Args:
            grant_id: The grant.
            now: The instant of use.
        """
        await self.db.execute(
            update(ExternalAccessGrant)
            .where(ExternalAccessGrant.id == grant_id, ExternalAccessGrant.revoked_at.is_(None))
            .values(last_used_at=now)
        )

    async def resolve(
        self, token_hash: str, kind: CredentialKind
    ) -> tuple[ExternalAccessGrant, User] | None:
        """The grant and account a secret opens, when the secret, the grant and the account hold
        and the key is of the kind asked.

        Args:
            token_hash: The SHA-256 digest of the presented secret.
            kind: The kind of key the door opens for.

        Returns:
            ``(grant, user)``, or None when any of them no longer holds, or the key is of
            another kind.
        """
        stmt = (
            select(ExternalAccessGrant, User)
            .join(
                ExternalAccessToken,
                (ExternalAccessToken.grant_id == ExternalAccessGrant.id)
                & (ExternalAccessToken.user_id == ExternalAccessGrant.user_id),
            )
            .join(User, User.id == ExternalAccessGrant.user_id)
            .where(
                ExternalAccessToken.token_hash == token_hash,
                ExternalAccessToken.revoked_at.is_(None),
                ExternalAccessGrant.kind == kind.value,
                ExternalAccessGrant.revoked_at.is_(None),
                User.is_active.is_(True),
                User.deleted_at.is_(None),
            )
        )
        row = (await self.db.execute(stmt)).first()
        return (row[0], row[1]) if row is not None else None
