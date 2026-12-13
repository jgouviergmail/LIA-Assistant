"""A run's context is told who the person is, read for that run (ADR-412).

The tools that hand a model the person's mail annotate which side of each message the
person is on, and the turn's nodes state the identity in their prompts: both read it from
the typed runtime context. It is read when the context is built, on a short session of
its own, and never written to the graph state: the checkpoints are not encrypted, while
the phone number is encrypted at rest in ``users``.
"""

from __future__ import annotations

from uuid import uuid4

import pytest

from src.domains.agents.context import runtime_context_builder
from src.domains.agents.context.runtime_context_builder import (
    build_runtime_context,
    with_owner_identity,
)
from src.domains.agents.models import create_initial_state
from src.infrastructure.owner_identity import OwnerIdentity
from tests.fixtures.conversation_cases import conversation_target
from tests.helpers.owner_identity import FICTIONAL_OWNER, install_owner_identity

pytestmark = pytest.mark.unit


async def test_the_run_is_told_who_the_person_is(monkeypatch: pytest.MonkeyPatch) -> None:
    install_owner_identity(monkeypatch, runtime_context_builder, FICTIONAL_OWNER)
    owner = uuid4()
    built = build_runtime_context(
        state=create_initial_state(owner, "session", "run"),
        target=conversation_target(owner, uuid4()),
    )

    told = await with_owner_identity(built)

    assert told.owner_identity == FICTIONAL_OWNER
    # The rest of the run's context is the one built.
    assert told.user_id == built.user_id and told.thread_id == built.thread_id


def test_the_state_never_carries_it() -> None:
    owner = uuid4()
    state = create_initial_state(owner, "session", "run")
    built = build_runtime_context(state=state, target=conversation_target(owner, uuid4()))

    assert "owner_identity" not in state
    assert built.owner_identity == OwnerIdentity.empty()
