"""A stopping worker admits nothing, and its stop never outlives its loop (ADR-117 amendment 2026-12-04).

The shutdown drain closes admissions on the loop it runs on. A worker runs one loop
for its whole life; a process that runs the application's lifespan again (a test
client, an embedding) does so on a new loop, which must admit as the first one did.
"""

import asyncio
from uuid import uuid4

import pytest

from src.core.conversation_execution import AdmissionsClosed
from src.core.conversation_target import ConversationKind, ConversationRef
from src.infrastructure.streaming import run_admission

pytestmark = pytest.mark.unit


def _target() -> ConversationRef:
    """Coordinates the gate refuses before reading anything."""
    return ConversationRef(
        owner_id=uuid4(),
        id=uuid4(),
        kind=ConversationKind.MAIN,
        revision=1,
        runtime_id=uuid4(),
    )


async def _close_then_reserve() -> None:
    run_admission._gate.close()
    await run_admission.reserve_execution(
        _target(), run_id=str(uuid4()), stream_id=str(uuid4()), relayed=False
    )


async def _admits() -> bool:
    return run_admission._gate.is_open()


def test_a_closed_gate_refuses_before_anything_is_reserved() -> None:
    with pytest.raises(AdmissionsClosed):
        asyncio.run(_close_then_reserve())


def test_a_stop_never_outlives_the_loop_that_drained() -> None:
    async def close() -> bool:
        run_admission._gate.close()
        return run_admission._gate.is_open()

    assert asyncio.run(close()) is False
    assert asyncio.run(_admits()) is True
