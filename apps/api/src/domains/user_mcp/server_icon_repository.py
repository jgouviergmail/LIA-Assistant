"""Reads and writes of the product icons of the person's MCP servers.

A lookup is CLAIMED in one statement before the web is asked: the row is inserted, or
taken over when it was looked up for another address or found nothing long enough ago —
so two tabs never both look, and an address change restarts it. Its result is written
only on its claim (same address digest, same claim instant): an older lookup still
running cannot write over a newer one. Reads serve one listing in one statement.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import and_, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import MCP_SERVER_ICON_RETRY_DAYS
from src.core.repository import BaseRepository
from src.domains.user_mcp.server_icons import UserMCPServerIcon


class UserMCPServerIconRepository(BaseRepository[UserMCPServerIcon]):
    """The product icons of the person's servers."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, UserMCPServerIcon)

    async def for_servers(self, server_ids: Sequence[UUID]) -> dict[UUID, UserMCPServerIcon]:
        """The icon row of each of these servers.

        Args:
            server_ids: The servers of one listing.

        Returns:
            Each server's row; a server never looked up is absent.
        """
        if not server_ids:
            return {}
        rows = await self.db.scalars(
            select(UserMCPServerIcon).where(UserMCPServerIcon.server_id.in_(server_ids))
        )
        return {row.server_id: row for row in rows}

    async def claim(self, server_id: UUID, address_digest: str, now: datetime) -> datetime | None:
        """Claim the lookup of a server's icon at an address, when one is due.

        Due: never looked up, looked up for another address, or nothing found more than
        ``MCP_SERVER_ICON_RETRY_DAYS`` ago — the rule ``icon_lookup.icon_view`` tells the
        page, proven equal on PostgreSQL. A takeover clears the previous icon.

        Args:
            server_id: The server, already checked as the person's.
            address_digest: The digest of the address being looked up.
            now: The claim instant; it is also the claim's token.

        Returns:
            The claim instant to write the result on, or None when no lookup is due.
        """
        retry_before = now - timedelta(days=MCP_SERVER_ICON_RETRY_DAYS)
        statement = pg_insert(UserMCPServerIcon).values(
            server_id=server_id, address_digest=address_digest, icon=None, looked_up_at=now
        )
        current = UserMCPServerIcon.__table__.c
        claimed = await self.db.scalar(
            statement.on_conflict_do_update(
                constraint="uq_user_mcp_server_icons_server",
                set_={
                    "address_digest": statement.excluded.address_digest,
                    "icon": None,
                    "looked_up_at": statement.excluded.looked_up_at,
                    # ON CONFLICT runs no ``onupdate``: the stamp is written here.
                    "updated_at": now,
                },
                where=or_(
                    current.address_digest != statement.excluded.address_digest,
                    and_(current.icon.is_(None), current.looked_up_at < retry_before),
                ),
            ).returning(UserMCPServerIcon.looked_up_at)
        )
        return claimed

    async def store(
        self, server_id: UUID, address_digest: str, claimed_at: datetime, icon: str
    ) -> bool:
        """Write a found icon on its claim.

        Args:
            server_id: The server.
            address_digest: The digest of the address the lookup was for.
            claimed_at: The claim instant :meth:`claim` returned.
            icon: The icon's data URI (the CHECK refuses any other shape).

        Returns:
            Whether the claim still held and the icon was written.
        """
        written = await self.db.scalar(
            update(UserMCPServerIcon)
            .where(
                UserMCPServerIcon.server_id == server_id,
                UserMCPServerIcon.address_digest == address_digest,
                UserMCPServerIcon.looked_up_at == claimed_at,
            )
            .values(icon=icon)
            .returning(UserMCPServerIcon.id)
        )
        return written is not None
