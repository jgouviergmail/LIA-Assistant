"""How many knowledge spaces, documents and linked sources the accounts hold, counted where they live.

The five gauges this reading feeds were, until 2026-12-04, moved by ``inc()`` and ``dec()``
at each creation and deletion. A process that starts knows none of the rows written before
it: every restart set them back to zero, and deleting an older row took them below it.
Under names saying "how many exist" they answered "created minus deleted since this worker
started". This reading is now their one writer.

A count is exact or it does not exist (ADR-185): it is an aggregate over the whole set,
read by the periodic sync (:mod:`src.infrastructure.observability.lifetime_metrics`) and
carried to the gauges by
:func:`src.infrastructure.observability.table_volume_metrics.sync_space_census`.

A system space (the built-in documentation) belongs to no account: it is left out, and the
documents it holds with it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.rag_spaces.models import (
    RAGDocument,
    RAGDocumentStatus,
    RAGDriveSource,
    RAGMailSource,
    RAGSpace,
)

#: Every status a document can hold. Each one is counted, at zero when no document holds
#: it: a status emptied since the last reading must not keep the figure it had.
DOCUMENT_STATUSES: Final[tuple[str, ...]] = (
    RAGDocumentStatus.PENDING,
    RAGDocumentStatus.PROCESSING,
    RAGDocumentStatus.READY,
    RAGDocumentStatus.ERROR,
    RAGDocumentStatus.REINDEXING,
)


@dataclass(frozen=True)
class SpaceCensus:
    """The exact counts of one reading.

    Attributes:
        spaces: Spaces owned by an account.
        active_spaces: Those of them their owner left switched on.
        documents_by_status: Documents held by those spaces, per status; every status of
            :data:`DOCUMENT_STATUSES` is present.
        drive_sources: Drive folders linked to a space.
        mail_sources: Mail labels linked to a space.
    """

    spaces: int
    active_spaces: int
    documents_by_status: dict[str, int]
    drive_sources: int
    mail_sources: int


async def space_census(db: AsyncSession) -> SpaceCensus:
    """Count the knowledge spaces, their documents and their linked sources.

    Args:
        db: Session of the periodic sync.

    Returns:
        The counts, each an aggregate over the whole table.
    """
    owned = RAGSpace.is_system.is_(False)
    spaces, active_spaces = (
        await db.execute(
            select(func.count(), func.count().filter(RAGSpace.is_active.is_(True)))
            .select_from(RAGSpace)
            .where(owned)
        )
    ).one()
    held = await db.execute(
        select(RAGDocument.status, func.count())
        .join(RAGSpace, RAGSpace.id == RAGDocument.space_id)
        .where(owned)
        .group_by(RAGDocument.status)
    )
    documents = dict.fromkeys(DOCUMENT_STATUSES, 0)
    for status, count in held.tuples():
        documents[status] = count
    drive_sources = await db.scalar(select(func.count()).select_from(RAGDriveSource))
    mail_sources = await db.scalar(select(func.count()).select_from(RAGMailSource))
    return SpaceCensus(
        spaces=spaces,
        active_spaces=active_spaces,
        documents_by_status=documents,
        drive_sources=drive_sources or 0,
        mail_sources=mail_sources or 0,
    )
