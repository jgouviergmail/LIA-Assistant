"""The leader's sweep that prunes checkpoint histories (ADR-022 amendment 2026-12-23).

What must hold of the sweep itself — the fence it goes through is held on real
PostgreSQL (``tests/integration/domains/conversations/test_checkpoint_pruning.py``):

- it says what became of every runtime it was offered, by name, so a sweep that pruned
  nothing is told apart from a sweep that found nothing;
- one runtime that fails never costs the others their prune, and the failure is counted;
- a sweep that cannot even read what to prune fails loudly;
- switched off, the job is not registered at all.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from prometheus_client import REGISTRY
from structlog.testing import capture_logs

from src.core.constants import SCHEDULER_JOB_CHECKPOINT_PRUNE
from src.domains.conversations.checkpoint_pruning import PruneOutcome
from src.infrastructure.scheduler import checkpoint_prune
from src.infrastructure.startup import scheduler_conversations

pytestmark = pytest.mark.unit


def _errors() -> float:
    labels = {"job_name": SCHEDULER_JOB_CHECKPOINT_PRUNE}
    return REGISTRY.get_sample_value("background_job_errors_total", labels) or 0.0


def _counted(status: str) -> float:
    labels = {"operation": "prune", "status": status}
    return REGISTRY.get_sample_value("checkpoint_operations_total", labels) or 0.0


def _offered(monkeypatch: pytest.MonkeyPatch, *answers: PruneOutcome | Exception) -> AsyncMock:
    """A sweep offered one runtime per answer; returns the door it will call."""
    monkeypatch.setattr(checkpoint_prune, "get_checkpointer", AsyncMock(return_value=MagicMock()))
    monkeypatch.setattr(
        checkpoint_prune,
        "prunable_runtimes",
        AsyncMock(return_value=[uuid4() for _ in answers]),
    )
    door = AsyncMock(side_effect=list(answers))
    monkeypatch.setattr(checkpoint_prune, "prune_idle_runtime", door)
    return door


async def test_a_sweep_says_what_became_of_every_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    _offered(
        monkeypatch,
        PruneOutcome.PRUNED,
        PruneOutcome.IN_USE,
        PruneOutcome.CONTENDED,
        PruneOutcome.PRUNED,
        PruneOutcome.RETIRED,
    )
    pruned, skipped = _counted("success"), _counted("skipped")

    with capture_logs() as logs:
        result = await checkpoint_prune.prune_checkpoint_history()

    assert result == {"pruned": 2, "in_use": 1, "retired": 1, "contended": 1, "failed": 0}
    (told,) = [entry for entry in logs if entry["event"] == "checkpoint_prune_sweep"]
    assert {key: told[key] for key in result} == result
    assert (_counted("success"), _counted("skipped")) == (pruned + 2, skipped + 3)


async def test_one_runtime_that_fails_never_costs_the_others_their_prune(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    door = _offered(monkeypatch, RuntimeError("a history no table explains"), PruneOutcome.PRUNED)
    errors, failed = _errors(), _counted("error")

    with capture_logs() as logs:
        result = await checkpoint_prune.prune_checkpoint_history()

    assert door.await_count == 2
    assert (result["pruned"], result["failed"]) == (1, 1)
    assert (_errors(), _counted("error")) == (errors + 1, failed + 1)
    (told,) = [entry for entry in logs if entry["event"] == "checkpoint_prune_failed"]
    assert told["error_type"] == "RuntimeError" and "history" not in str(told)


async def test_a_sweep_that_cannot_read_what_to_prune_fails_loudly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _offered(monkeypatch)
    monkeypatch.setattr(
        checkpoint_prune, "prunable_runtimes", AsyncMock(side_effect=ConnectionError())
    )
    errors = _errors()

    with pytest.raises(ConnectionError):
        await checkpoint_prune.prune_checkpoint_history()

    assert _errors() == errors + 1


async def test_a_sweep_offers_no_more_than_its_batch(monkeypatch: pytest.MonkeyPatch) -> None:
    _offered(monkeypatch)
    monkeypatch.setattr(checkpoint_prune.settings, "checkpoint_prune_batch_size", 7)

    await checkpoint_prune.prune_checkpoint_history()

    listing: Any = checkpoint_prune.prunable_runtimes
    assert listing.await_args.kwargs == {"limit": 7}


class _Scheduler:
    """What a registration asked of the scheduler."""

    def __init__(self) -> None:
        self.jobs: dict[str, dict[str, Any]] = {}

    def add_job(self, func: Any, **kwargs: Any) -> None:
        self.jobs[kwargs["id"]] = {"func": func, **kwargs}


def test_the_sweep_is_registered_with_the_interval_the_operator_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(scheduler_conversations.settings, "checkpoint_prune_enabled", True)
    monkeypatch.setattr(scheduler_conversations.settings, "checkpoint_prune_interval_seconds", 900)
    scheduler = _Scheduler()

    scheduler_conversations.register_checkpoint_prune(scheduler)  # type: ignore[arg-type]

    job = scheduler.jobs[SCHEDULER_JOB_CHECKPOINT_PRUNE]
    assert job["func"] is checkpoint_prune.prune_checkpoint_history
    assert (job["trigger"], job["seconds"], job["max_instances"]) == ("interval", 900, 1)
    assert job["jitter"] > 0 and job["replace_existing"] is True


def test_switched_off_the_sweep_is_not_registered(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(scheduler_conversations.settings, "checkpoint_prune_enabled", False)
    scheduler = _Scheduler()

    scheduler_conversations.register_checkpoint_prune(scheduler)  # type: ignore[arg-type]

    assert scheduler.jobs == {}
