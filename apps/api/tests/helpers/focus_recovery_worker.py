"""Disposable producer process used to prove the operator's exact-boot recovery."""

import asyncio
import json
import sys
from uuid import UUID, uuid4

from src.infrastructure.observability import logging_bootstrap as _logging_bootstrap  # noqa: F401

# isort: split

from src.domains.focus.attempt_schemas import CoachRequest
from src.domains.focus.attempts import FocusAttempts
from src.domains.focus.schemas import CreateInterval
from src.domains.focus.service import FocusService
from src.infrastructure.database.registry import import_all_models
from src.infrastructure.database.session import close_db, get_db_context


async def main(owners: list[UUID]) -> None:
    """Reserve twice, dispatch once, release SQL, then wait to be killed by the test."""
    import_all_models()
    try:
        for index, owner in enumerate(owners):
            async with get_db_context() as db:
                service = FocusService(db)
                grant = await service.grant(owner)
                await service.create(
                    owner,
                    CreateInterval(
                        command_id=uuid4(), resource_id=grant.resource_id, grant=grant.grant
                    ),
                )
                _, reservation = await FocusAttempts(db).reserve(
                    owner,
                    grant.resource_id,
                    CoachRequest(
                        command_id=uuid4(),
                        revision=1,
                        purpose="prepare",
                        selected_text="Fixture",
                        consent=True,
                    ),
                )
                assert reservation is not None
            if index:
                async with get_db_context() as db:
                    await FocusAttempts(db).claim_dispatch(reservation)
    finally:
        await close_db()
    # A framing marker for the parent, not an application log or account content.
    sys.stdout.write("FIXTURE_READY\n")
    sys.stdout.flush()
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main([UUID(value) for value in json.loads(sys.argv[1])]))
