"""The vault's rows, one account at a time (ADR-419): every statement names the account."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.repository import BaseRepository
from src.domains.vault.models import VaultLogin


class VaultLoginRepository(BaseRepository[VaultLogin]):
    """The logins of one account at a time."""

    def __init__(self, db: AsyncSession) -> None:
        """Bind the repository to a session.

        Args:
            db: The caller's session.
        """
        super().__init__(db, VaultLogin)

    async def logins_of(self, user_id: UUID) -> list[VaultLogin]:
        """Every login the account kept, by site (one login per site).

        Args:
            user_id: The account.

        Returns:
            The logins.
        """
        result = await self.db.execute(
            select(VaultLogin).where(VaultLogin.user_id == user_id).order_by(VaultLogin.site)
        )
        return list(result.scalars().all())

    async def count_logins(self, user_id: UUID) -> int:
        """How many logins the account keeps.

        Args:
            user_id: The account.

        Returns:
            The exact count.
        """
        count = await self.db.scalar(
            select(func.count()).select_from(VaultLogin).where(VaultLogin.user_id == user_id)
        )
        return int(count or 0)

    async def login_of(self, user_id: UUID, login_id: UUID) -> VaultLogin | None:
        """One login of the account; None for another account's or none.

        Args:
            user_id: The account.
            login_id: The login.

        Returns:
            The row, or None.
        """
        result = await self.db.execute(
            select(VaultLogin).where(VaultLogin.id == login_id, VaultLogin.user_id == user_id)
        )
        return result.scalar_one_or_none()

    async def login_for_site(self, user_id: UUID, site: str) -> VaultLogin | None:
        """The account's login for a site, if it keeps one.

        Args:
            user_id: The account.
            site: The site (``vault/sites.normalize_site``).

        Returns:
            The row, or None.
        """
        result = await self.db.execute(
            select(VaultLogin).where(VaultLogin.user_id == user_id, VaultLogin.site == site)
        )
        return result.scalar_one_or_none()

    async def site_kept(self, user_id: UUID, site: str) -> bool:
        """Whether the account already keeps a login for this site.

        Args:
            user_id: The account.
            site: The site (``vault/sites.normalize_site``).

        Returns:
            True when one is kept.
        """
        return await self.login_for_site(user_id, site) is not None

    async def remove_login(self, user_id: UUID, login_id: UUID) -> bool:
        """Delete one login of the account.

        Args:
            user_id: The account.
            login_id: The login.

        Returns:
            Whether a login of the account was deleted.
        """
        result = await self.db.execute(
            delete(VaultLogin)
            .where(VaultLogin.id == login_id, VaultLogin.user_id == user_id)
            .returning(VaultLogin.id)
        )
        return result.scalar_one_or_none() is not None
