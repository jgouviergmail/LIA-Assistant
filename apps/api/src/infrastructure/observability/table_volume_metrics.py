"""Publish the common database volume reading for each retained record's owner."""

from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.agents.effects.volume import ledger_volume
from src.domains.media.ai.volume import receipt_volume
from src.domains.proactive_discussions.volume import discussion_volume
from src.infrastructure.observability.metrics_effects import ledger_bytes, ledger_rows
from src.infrastructure.observability.metrics_media import (
    media_ai_receipt_bytes,
    media_ai_receipt_rows,
)
from src.infrastructure.observability.metrics_proactive_discussions import (
    proactive_discussion_table_bytes,
    proactive_discussion_table_rows,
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
