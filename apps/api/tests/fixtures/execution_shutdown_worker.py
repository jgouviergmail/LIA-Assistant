"""A disposable uvicorn worker stopped by a real signal while it holds a real graph.

Only ``test_held_execution_drain_process`` launches this helper, with its
disposable database URL in the environment and the suite's Redis in its
settings. No provider or external effect is called: the producer's stream waits
forever, so only the shutdown can end it.

Arguments: the conversation id to admit, then ``drain`` (the lifespan runs the
production drain) or ``abandon`` (it does not — what a worker did before the
2026-12-04 amendment).
"""

import asyncio
import os
import sys
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, MutableMapping
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import patch
from uuid import UUID, uuid4

import uvicorn
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from src.core.conversation_execution import RunAdmission
from src.domains.agents.api.background_runner import spawn_chat_run_producer
from src.domains.agents.api.schemas import ChatStreamChunk
from src.domains.conversations.catalogue_service import conversation_ref
from src.domains.conversations.models import Conversation
from src.infrastructure.database.registry import import_all_models
from src.infrastructure.streaming import run_admission, runtime_redis

Scope = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]
Send = Callable[[MutableMapping[str, Any]], Awaitable[None]]


def build_app(conversation_id: UUID, *, drain: bool) -> Callable[[Scope, Receive, Send], Any]:
    """An ASGI app whose lifespan holds one execution, then drains it or not."""
    import_all_models()
    engine = create_async_engine(os.environ["TEST_RECOVERY_DATABASE_URL"], hide_parameters=True)

    @asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(engine, expire_on_commit=False) as db:
            yield db
            await db.commit()

    # Connection composition alone; every SQL and Redis transition stays production code.
    for module in (run_admission, runtime_redis):
        patch.object(module, "get_db_context", session).start()

    async def forever() -> AsyncGenerator[ChatStreamChunk]:
        yield ChatStreamChunk(type="token", content="partial", metadata=None)
        await asyncio.Event().wait()

    async def start() -> None:
        async with AsyncSession(engine) as db:
            row = await db.scalar(select(Conversation).where(Conversation.id == conversation_id))
        assert row is not None
        admission = await run_admission.reserve_execution(
            conversation_ref(row), run_id=str(uuid4()), stream_id=str(uuid4()), relayed=True
        )
        assert isinstance(admission, RunAdmission)
        spawn_chat_run_producer(chat_stream=forever(), admission=admission, session_id="process")
        sys.stdout.write(f"READY:{admission.activity_id}\n")
        sys.stdout.flush()

    async def stop() -> None:
        if drain:
            await run_admission.drain_held_executions(timeout=0)
            await run_admission.report_executions_left_open()
        sys.stdout.write("STOPPED\n")
        sys.stdout.flush()

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "lifespan":
            return
        while True:
            message = await receive()
            if message["type"] == "lifespan.startup":
                await start()
                await send({"type": "lifespan.startup.complete"})
            elif message["type"] == "lifespan.shutdown":
                await stop()
                await send({"type": "lifespan.shutdown.complete"})
                return

    return app


if __name__ == "__main__":
    application = build_app(UUID(sys.argv[1]), drain=sys.argv[2] == "drain")
    # ``info`` prints uvicorn's « Application startup complete. »: a signal landing
    # before it makes uvicorn skip the lifespan shutdown, so the test waits for it.
    uvicorn.Server(
        uvicorn.Config(application, host="127.0.0.1", port=0, lifespan="on", log_level="info")
    ).run()
