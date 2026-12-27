"""A disposable worker that holds its liveness lock and one attested graph, until killed outright.

Only ``test_orphan_recovery_process`` launches this helper, with its disposable database
URL in the environment. It never closes what it admits: it is killed with no warning, as a
worker SIGKILLed by Docker, the out-of-memory killer or a segfault is. No provider or
external effect is called.

Argument: the conversation id to admit. Prints ``READY:<activity id>:<boot id>`` once
the execution is attested.
"""

import asyncio
import os
import sys
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from src.core.conversation_execution import RunAdmission
from src.domains.conversations.catalogue_service import conversation_ref
from src.domains.conversations.execution_repository import ConversationExecutionRepository
from src.domains.conversations.models import Conversation
from src.infrastructure.database.registry import import_all_models
from src.infrastructure.database.worker_liveness import WorkerLiveness
from tests.fixtures.worker_liveness import sessions_on


async def hold_and_wait(conversation_id: UUID) -> None:
    """Hold the lock, admit one graph on this boot's behalf, then wait to be killed."""
    import_all_models()
    url = os.environ["TEST_RECOVERY_DATABASE_URL"]
    engine = create_async_engine(url, hide_parameters=True)
    boot = uuid4()
    # The holder asks about its lock on the database that holds it. By default it asks
    # the application's pool, whose settings name another database when the suite runs
    # on Testcontainers: the lock then reads free every period, is dropped and taken
    # again, and an admission falling between the two finds a living worker dead.
    holder = WorkerLiveness(boot, url, check_seconds=0.2, probe_sessions=sessions_on(engine))
    holder.start()
    async with asyncio.timeout(30):
        while not holder.held:
            await asyncio.sleep(0.02)
    async with AsyncSession(engine) as db:
        row = await db.scalar(select(Conversation).where(Conversation.id == conversation_id))
        assert row is not None
        admission = await ConversationExecutionRepository(db).admit(
            conversation_ref(row), run_id=str(uuid4()), stream_id=str(uuid4()), worker_id=boot
        )
        await db.commit()
    assert isinstance(admission, RunAdmission)
    sys.stdout.write(f"READY:{admission.activity_id}:{boot}\n")
    sys.stdout.flush()
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(hold_and_wait(UUID(sys.argv[1])))
