"""A hidden native panel performs no capture, SQL, encryption or Redis work."""

from typing import Any
from unittest.mock import AsyncMock, Mock, patch
from uuid import UUID, uuid4

import pytest

from src.core.conversation_source import InvocationSource, conversation_source_scope
from src.core.conversation_target import ConversationKind, ConversationRef
from src.core.debug_observation import install_observer, jev_observation_scope
from src.domains.llm_config.jev_registry import JevUsage
from src.infrastructure.llm import jev_debug_store as store
from src.infrastructure.llm.typesafe_client import ChoiceQuestion
from tests.helpers.debug_observation import ObservationProbe, observing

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


def _begin(owner: UUID, usage: JevUsage = JevUsage.STORY_REPEAT) -> Any:
    return store.begin_trace(
        user_id=owner,
        usage=usage,
        run_id="run",
        model="jev",
        state="synthetic",
        question=ChoiceQuestion(instructions="Choose.", criteria={"a": "A", "none": "None"}),
    )


async def test_a_call_of_work_bound_to_no_discussion_is_never_captured() -> None:
    """A sweep, a meeting, the radio: an open panel shows none of their calls."""
    probe = ObservationProbe()
    install_observer(probe)
    try:
        trace = await _begin(UUID(int=1))
    finally:
        install_observer(None)
    assert trace is None and not probe.bodies


async def test_a_call_for_another_account_is_never_shown_in_this_discussion() -> None:
    with observing(owner_id=UUID(int=1)) as probe:
        trace = await _begin(UUID(int=9))
    assert trace is None and not probe.bodies


async def test_a_call_and_its_updates_are_filed_in_the_view_of_its_discussion() -> None:
    """Captured in its discussion's JEV view, and settled there from wherever it runs."""
    owner = UUID(int=1)
    target = ConversationRef(owner, UUID(int=2), ConversationKind.MAIN, 1, UUID(int=3))
    probe = ObservationProbe()
    install_observer(probe)
    try:
        with conversation_source_scope(InvocationSource(target, "run", "stream")):
            trace = await _begin(owner)
        # The consumer settles it after the turn's scope ended: it stays in its own view.
        await store.record_action(owner, trace, action="observed", outcome="observed")
    finally:
        install_observer(None)
    view = jev_observation_scope(target.id, target.revision)
    assert trace is not None and trace.scope == view
    assert probe.captures == [(str(owner), view), (str(owner), view)]
    # The view routes the trace; it is never written into what the panel reads.
    assert all('"scope"' not in body for body in probe.bodies)


async def test_native_trace_is_queued_without_awaiting_a_storage_write_and_close_stops_copy() -> (
    None
):
    owner = UUID(int=7)
    with (
        observing(owner_id=owner) as observer,
        patch.object(store, "get_db_context", Mock(), create=True) as db,
        patch.object(store, "write_trace", AsyncMock()) as write,
    ):
        trace = await store.begin_trace(
            user_id=owner,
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
        await store.record_action(owner, trace, action="selected", outcome="success")
        assert len(observer.bodies) == before
        db.assert_not_called()
        write.assert_not_awaited()
