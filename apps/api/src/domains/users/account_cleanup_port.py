"""Native account cleanup is composed by infrastructure, not imported by users."""

from typing import Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


class AccountCleanupPort(Protocol):
    """Actual cleanup operations, each owning short sessions around its I/O."""

    async def cleanup_page(self, sessions: async_sessionmaker[AsyncSession], owner: UUID) -> int:
        """Attempt bounded runtime/file work and return explicitly removed file count."""
        ...

    async def purge_store(self, owner: UUID) -> int:
        """Remove exact account namespaces through the native Store API."""
        ...

    async def erase_platform_accounts(self, owner: UUID) -> None:
        """Erase what LIA created in the person's name at managed platforms (ADR-413).

        Best effort, before the purge removes the keys and sessions it needs; never
        raises but a cancellation.
        """
        ...

    async def release_orphan_work(self, owner: UUID) -> None:
        """Free what workers killed outright left holding the account, before it is staged.

        Its turn, its Live session and its file effects, each only once PostgreSQL attests
        the worker's session gone (ADR-378 amendment 2026-12-04). Never raises: what cannot
        be freed holds the erasure back, as it always did.
        """
        ...


_cleanup: AccountCleanupPort | None = None


def configure_account_cleanup(port: AccountCleanupPort | None) -> None:
    """Install at startup or withdraw during isolated composition tests."""
    global _cleanup
    _cleanup = port


def account_cleanup() -> AccountCleanupPort:
    """Refuse unconfigured cleanup before retiring personal data."""
    if _cleanup is None:
        raise RuntimeError("Account cleanup was not configured at startup")
    return _cleanup
