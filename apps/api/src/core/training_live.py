"""Destination authority offered to native Live without a domain import edge."""

from typing import Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.conversation_execution import ExecutionRevoked, TrainingLiveTarget


class TrainingLiveAuthority(Protocol):
    """Hold only SQL source/account authority; never a provider or transport."""

    async def hold(self, db: AsyncSession, target: TrainingLiveTarget) -> None:
        """Refuse a withdrawn, stale, expired or inactive attempt generation."""

    async def prepare(
        self, db: AsyncSession, owner: UUID, attempt: UUID, revision: int, command: UUID
    ) -> TrainingLiveTarget:
        """Freeze a fresh manually requested connection under the native Live fence."""


_authority: TrainingLiveAuthority | None = None


def install_training_live(authority: TrainingLiveAuthority) -> None:
    """Install the explicit owning adapter at application composition."""
    global _authority
    _authority = authority


def training_live() -> TrainingLiveAuthority:
    """A missing destination implementation cannot authorize a native effect."""
    if _authority is None:
        raise ExecutionRevoked()
    return _authority


def assert_training_live_installed() -> None:
    """Fail application composition before any training Live request is served."""
    if _authority is None:
        raise RuntimeError("training_live_authority_not_installed")
