"""Receipt retention is measured; only account deletion removes execution authority."""

from sqlalchemy.ext.asyncio import AsyncSession

from src.infrastructure.database.table_volume import TableVolume, table_volume


async def receipt_volume(db: AsyncSession) -> list[TableVolume]:
    """Read the receipt table's row estimate and actual bytes, including indexes."""
    return await table_volume(db, ("media_ai_requests",))
