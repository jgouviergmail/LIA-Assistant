"""SQL privacy port offered by training, without reverse imports from source domains."""

from typing import Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession


class TrainingLifecycle(Protocol):
    """Source/account changes withdraw copied fiction in the caller's transaction."""

    async def account(self, db: AsyncSession, owner: UUID) -> None:
        """Withdraw this account's work and copies derived from its tickets."""

    async def source(self, db: AsyncSession, ticket: UUID) -> None:
        """Withdraw copies of the ticket and its child tickets, without network work."""


_lifecycle: TrainingLifecycle | None = None


def install_training_lifecycle(lifecycle: TrainingLifecycle) -> None:
    """Install the owning adapter before any source mutation is served."""
    global _lifecycle
    _lifecycle = lifecycle


def training_lifecycle() -> TrainingLifecycle:
    """Refuse a privacy mutation when its withdrawal owner is missing."""
    if _lifecycle is None:
        raise RuntimeError("training_lifecycle_not_installed")
    return _lifecycle
