"""A hidden native panel performs no capture, SQL, encryption or Redis work."""

from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

import pytest

from src.domains.llm_config.jev_registry import JevUsage
from src.infrastructure.llm import jev_debug_store as store
from src.infrastructure.llm.typesafe_client import ChoiceQuestion
from tests.helpers.debug_observation import observing

pytestmark = pytest.mark.unit


async def test_hidden_native_begin_does_not_read_account_or_project() -> None:
    with (
        observing() as observer,
        patch.object(store, "get_db_context", Mock(), create=True) as db,
        patch.object(store, "context_preview", Mock()) as project,
    ):
        observer.visible = False
        trace = await store.begin_trace(
            user_id=uuid4(),
            usage=JevUsage.MEETING_TEMPLATE,
            run_id="run",
            model="jev",
            state="synthetic",
            question=ChoiceQuestion(instructions="Choose.", criteria={"a": "A", "none": "None"}),
        )
        assert trace is None and not observer.bodies
        db.assert_not_called()
        project.assert_not_called()


async def test_native_trace_is_queued_without_awaiting_a_storage_write_and_close_stops_copy() -> (
    None
):
    with (
        observing() as observer,
        patch.object(store, "get_db_context", Mock(), create=True) as db,
        patch.object(store, "write_trace", AsyncMock()) as write,
    ):
        trace = await store.begin_trace(
            user_id=uuid4(),
            usage=JevUsage.MEETING_TEMPLATE,
            run_id="run",
            model="jev",
            state={"apiKey": "SECRET", "fact": "synthetic"},
            question=ChoiceQuestion(instructions="Choose.", criteria={"a": "A", "none": "None"}),
        )
        assert trace is not None and observer.bodies
        assert "SECRET" not in observer.bodies[0]
        before = len(observer.bodies)
        observer.visible = False
        await store.record_action(uuid4(), trace, action="selected", outcome="success")
        assert len(observer.bodies) == before
        db.assert_not_called()
        write.assert_not_awaited()
