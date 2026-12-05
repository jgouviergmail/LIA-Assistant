"""
Base database models with common fields and utilities.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, MappedColumn, mapped_column

from src.infrastructure.database.session import Base

#: The comment every liveness attestation carries in the schema.
LIVENESS_ATTESTED_COMMENT = (
    "PostgreSQL attested, in the transaction that created this claim, that its worker "
    "boot held its liveness lock: only such a claim is freed without an operator once "
    "that lock is free (ADR-378 amendment 2026-12-04)."
)


def liveness_attested_column() -> MappedColumn[bool]:
    """A durable claim's liveness attestation, false for every row written before it.

    Decided by the server when the claim is created (``worker_liveness.
    boot_holds_its_lock``), never by its writer; a release that never held the lock
    leaves the default, so a rolling deployment never reads an old worker's work as
    orphaned.

    Returns:
        The mapped column.
    """
    return mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
        comment=LIVENESS_ATTESTED_COMMENT,
    )


class TimestampMixin:
    """Mixin to add created_at and updated_at timestamps to models."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
    )


class UUIDMixin:
    """Mixin to add UUID primary key to models."""

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        nullable=False,
    )


class BaseModel(Base, UUIDMixin, TimestampMixin):
    """
    Base model class with UUID primary key and timestamps.
    All domain models should inherit from this class.
    """

    __abstract__ = True

    def dict(self) -> dict[str, Any]:
        """Convert model to dictionary."""
        return {c.name: getattr(self, c.name) for c in self.__table__.columns}
