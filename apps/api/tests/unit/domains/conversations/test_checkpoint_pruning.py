"""What a prune says of a runtime it did not prune (ADR-022 amendment 2026-12-23).

A runtime in use, a runtime retired and a runtime that moved while the prune looked at
it are three expected answers, each named: the sweep tries again or lets go. Anything
else is a defect and is raised, never read as « nothing to prune ». The fence itself is
held on real PostgreSQL (``tests/integration/domains/conversations``).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from psycopg import errors

from src.domains.conversations import checkpoint_pruning
from src.domains.conversations.checkpoint_pruning import PruneOutcome, prune_idle_runtime
from src.domains.conversations.runtime_persistence import (
    RetiredConversationRuntime,
    RuntimeInUse,
)

pytestmark = pytest.mark.unit


def _refusing(failure: BaseException) -> Callable[..., Any]:
    """A fence that refuses to open, as the real one does on its first statement."""

    @asynccontextmanager
    async def fence(*_args: Any, **_kwargs: Any) -> AsyncIterator[None]:
        raise failure
        yield  # pragma: no cover - a fence that never opens

    return fence


@pytest.mark.parametrize(
    ("failure", "outcome"),
    [
        (RuntimeInUse(), PruneOutcome.IN_USE),
        (RetiredConversationRuntime(), PruneOutcome.RETIRED),
        (errors.LockNotAvailable("held"), PruneOutcome.CONTENDED),
        (errors.SerializationFailure("moved"), PruneOutcome.CONTENDED),
        (errors.DeadlockDetected("crossed"), PruneOutcome.CONTENDED),
    ],
    ids=["a turn runs", "retired", "a retirement holds it", "it moved", "two prunes crossed"],
)
async def test_an_expected_refusal_is_named(
    monkeypatch: pytest.MonkeyPatch, failure: BaseException, outcome: PruneOutcome
) -> None:
    monkeypatch.setattr(checkpoint_pruning, "idle_runtime_snapshot", _refusing(failure))

    assert await prune_idle_runtime(MagicMock(), uuid4()) is outcome


@pytest.mark.parametrize(
    "failure",
    [
        NotImplementedError("keep_latest can't prune threads that use a DeltaChannel"),
        errors.UndefinedTable("checkpoints"),
        errors.QueryCanceled("statement timeout"),
    ],
    ids=["a history the library cannot prune", "a missing table", "a statement cut short"],
)
async def test_anything_else_is_raised(
    monkeypatch: pytest.MonkeyPatch, failure: BaseException
) -> None:
    monkeypatch.setattr(checkpoint_pruning, "idle_runtime_snapshot", _refusing(failure))

    with pytest.raises(type(failure)):
        await prune_idle_runtime(MagicMock(), uuid4())
