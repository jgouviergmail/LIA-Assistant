"""Fail-closed SQL lifecycle port, offered by Focus without reverse domain imports."""

from typing import Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession


class FocusLifecycle(Protocol):
    """Privacy changes join their caller's transaction; no network or event side effect."""

    async def account(self, db: AsyncSession, owner: UUID) -> None:
        """Revoke the account's pending and shared work."""

    async def pair(self, db: AsyncSession, first: UUID, second: UUID) -> None:
        """Detach incompatible memberships silently in the severance transaction."""

    async def source(self, db: AsyncSession, ticket: UUID) -> None:
        """Withdraw unsaved source-derived answers and pending exports."""


_lifecycle: FocusLifecycle | None = None


def install_focus_lifecycle(lifecycle: FocusLifecycle) -> None:
    """Bind the owning adapter before native mutations are served."""
    global _lifecycle
    _lifecycle = lifecycle


def focus_lifecycle() -> FocusLifecycle:
    """Refuse a privacy transition when its atomic revocation owner is missing."""
    if _lifecycle is None:
        raise RuntimeError("focus_lifecycle_not_installed")
    return _lifecycle
