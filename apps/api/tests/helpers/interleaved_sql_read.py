"""Commit a real concurrent change after a reader's first SQL snapshot is acquired."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from sqlalchemy import event
from sqlalchemy.engine import AdaptedConnection, Connection, Engine


@asynccontextmanager
async def interleaved_read(
    table: str, change: Callable[[], Awaitable[None]], *, skip: int = 0
) -> AsyncIterator[None]:
    """Hold a fetched SELECT until another connection commits, without replacing SQL.

    The first result retains its actual PostgreSQL snapshot. A reader issuing a
    second READ COMMITTED statement observes the intervening committed change.
    Both tasks are joined on every exit, including failure and cancellation.
    """
    fetched, changed = asyncio.Event(), asyncio.Event()
    matches = 0

    def after_read(
        connection: Connection,
        _cursor: object,
        statement: str,
        _parameters: object,
        _context: object,
        _executemany: bool,
    ) -> None:
        nonlocal matches
        if fetched.is_set() or table not in statement:
            return
        if not statement.lstrip().upper().startswith(("SELECT", "WITH")):
            return
        matches += 1
        if matches <= skip:
            return
        fetched.set()
        adapted = connection.connection.dbapi_connection
        assert isinstance(adapted, AdaptedConnection)
        adapted.run_async(lambda _driver: changed.wait())

    async def mutate() -> None:
        await fetched.wait()
        try:
            await change()
        finally:
            changed.set()

    async with asyncio.timeout(30), asyncio.TaskGroup() as tasks:
        writer = tasks.create_task(mutate())
        # Native readers and the test writer may own separate pools to the same
        # disposable database. Observe their real connections without replacing
        # the reader's session factory.
        event.listen(Engine, "after_cursor_execute", after_read)
        try:
            yield
            assert fetched.is_set(), "The reader did not query the declared table"
        finally:
            event.remove(Engine, "after_cursor_execute", after_read)
            if not fetched.is_set():
                writer.cancel()
