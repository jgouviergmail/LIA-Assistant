"""Short repeatable reads keep topic rules, source authority and the page on one snapshot."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession

from src.infrastructure.database.session import get_db_context


@asynccontextmanager
async def news_snapshot() -> AsyncIterator[AsyncSession]:
    """Release the connection before rendering, waiting, remote I/O or model preparation."""
    async with get_db_context() as db:
        await db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        yield db
