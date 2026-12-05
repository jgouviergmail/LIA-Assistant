"""Carry to their gauges what the database alone can count.

The volume each retained record occupies, read the same way for every owner, and the
exact counts of the knowledge spaces (ADR-185).
"""

from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.agents.effects.volume import ledger_volume
from src.domains.media.ai.volume import receipt_volume
from src.domains.proactive_discussions.volume import discussion_volume
from src.domains.rag_spaces.census import space_census
from src.infrastructure.observability.metrics_effects import ledger_bytes, ledger_rows
from src.infrastructure.observability.metrics_media import (
    media_ai_receipt_bytes,
    media_ai_receipt_rows,
)
from src.infrastructure.observability.metrics_proactive_discussions import (
    proactive_discussion_table_bytes,
    proactive_discussion_table_rows,
)
from src.infrastructure.observability.metrics_rag_spaces import (
    rag_documents_total_count,
    rag_drive_sources_total_count,
    rag_mail_sources_total_count,
    rag_spaces_active_count,
    rag_spaces_total_count,
)


async def sync_ledger_volume(db: AsyncSession) -> None:
    """Measure the transparency registers retained until account deletion."""
    for volume in await ledger_volume(db):
        ledger_rows.labels(table=volume.table).set(volume.rows)
        ledger_bytes.labels(table=volume.table).set(volume.size_bytes)


async def sync_discussion_volume(db: AsyncSession) -> None:
    """Measure the retained proactive discussion executions."""
    for volume in await discussion_volume(db):
        proactive_discussion_table_rows.labels(table=volume.table).set(volume.rows)
        proactive_discussion_table_bytes.labels(table=volume.table).set(volume.size_bytes)


async def sync_media_receipt_volume(db: AsyncSession) -> None:
    """Measure durable Media replay authority independently of its result cache."""
    for volume in await receipt_volume(db):
        media_ai_receipt_rows.set(volume.rows)
        media_ai_receipt_bytes.set(volume.size_bytes)


async def sync_space_census(db: AsyncSession) -> None:
    """Set the knowledge spaces' gauges to the counts the database holds.

    Every document status is set, at zero when none holds it, so a status emptied since the
    last reading does not keep its former figure.

    Args:
        db: Session of the periodic sync.
    """
    census = await space_census(db)
    rag_spaces_total_count.set(census.spaces)
    rag_spaces_active_count.set(census.active_spaces)
    for status, count in census.documents_by_status.items():
        rag_documents_total_count.labels(status=status).set(count)
    rag_drive_sources_total_count.set(census.drive_sources)
    rag_mail_sources_total_count.set(census.mail_sources)
