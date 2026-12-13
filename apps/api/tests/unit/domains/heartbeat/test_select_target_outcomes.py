"""What ``select_target`` counts, and what it refuses to read as a silence.

Every way out of a heartbeat decision is one outcome of one counter, so the
share that notified is a ratio of the same series. A decision that could NOT be
taken — the model failed, a source broke the aggregation — is not a silence:
it used to return « no target », which the moment sweep filed as the model
choosing to say nothing and which consumed the moment (measured 2026-12-08).
"""

from __future__ import annotations

import ast
import inspect
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any, get_args
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from prometheus_client import CollectorRegistry, Counter

from src.domains.heartbeat import proactive_task as module
from src.domains.heartbeat.models import HeartbeatTrigger
from src.domains.heartbeat.proactive_task import HeartbeatProactiveTask
from src.domains.heartbeat.schemas import (
    HeartbeatContext,
    HeartbeatDecision,
    HeartbeatOutcome,
)
from src.domains.moments.schemas import ServedMoment
from src.infrastructure.observability.metrics_heartbeat import heartbeat_decisions_total
from src.infrastructure.proactive.base import ProactiveSelectionError

pytestmark = pytest.mark.unit


def _counted(trigger: str, outcome: HeartbeatOutcome) -> float:
    return float(
        heartbeat_decisions_total.labels(trigger=trigger, outcome=outcome.value)._value.get()
    )


def _something_to_decide_on() -> HeartbeatContext:
    return HeartbeatContext(calendar_events=[{"summary": "Sample", "start": "1", "end": "2"}])


def _decided(decision: HeartbeatDecision) -> tuple[Any, ...]:
    return (decision, 12, 3, 0, 0, ())


async def _select(
    task: HeartbeatProactiveTask,
    *,
    context: HeartbeatContext | None = None,
    decision: HeartbeatDecision | Exception | None = None,
    last_seen: datetime | None = None,
    aggregation: Exception | None = None,
) -> tuple[Any, AsyncMock]:
    """Run the real ``select_target`` with its three boundaries replaced."""

    @asynccontextmanager
    async def _db() -> Any:
        account = SimpleNamespace(id=uuid4(), language="en", last_login=None)
        yield SimpleNamespace(get=AsyncMock(return_value=account))

    model = AsyncMock()
    if isinstance(decision, Exception):
        model.side_effect = decision
    elif decision is not None:
        model.return_value = _decided(decision)
    aggregate = AsyncMock(return_value=context or _something_to_decide_on())
    if aggregation is not None:
        aggregate.side_effect = aggregation

    with (
        patch.object(module, "get_db_context", _db),
        patch.object(module, "last_seen_at", AsyncMock(return_value=last_seen)),
        patch.object(module.ContextAggregator, "aggregate", aggregate),
        patch.object(module, "get_heartbeat_decision", model),
        patch.object(HeartbeatProactiveTask, "_track_skip_tokens", AsyncMock()),
    ):
        return await task.select_target(uuid4()), model


def test_every_series_is_exported_at_zero() -> None:
    """``increase()`` cannot see the increment that CREATES a series.

    A decision that failed once would read 0 on the panel that exists to show
    it, so each trigger × outcome is exported at zero. Proven on a fresh counter
    in a fresh registry: a series another test created cannot stand in for the
    export, and a test that clears the shared registry cannot hide it.
    """
    registry = CollectorRegistry()
    fresh = Counter("heartbeat_decisions", "test", ["trigger", "outcome"], registry=registry)

    with patch.object(module, "heartbeat_decisions_total", fresh):
        module._export_decision_series()

    for trigger in get_args(HeartbeatTrigger):
        for outcome in HeartbeatOutcome:
            labels = {"trigger": trigger, "outcome": outcome.value}
            assert registry.get_sample_value("heartbeat_decisions_total", labels) == 0


def test_the_export_runs_when_the_module_is_imported() -> None:
    """The function is only worth something if the module calls it at import."""
    tree = ast.parse(inspect.getsource(module))
    called_at_import = {
        statement.value.func.id
        for statement in tree.body
        if isinstance(statement, ast.Expr)
        and isinstance(statement.value, ast.Call)
        and isinstance(statement.value.func, ast.Name)
    }

    assert "_export_decision_series" in called_at_import


class TestEveryWayOutIsCounted:
    async def test_an_account_absent_for_too_long_costs_no_model_call(self) -> None:
        before = _counted("tick", HeartbeatOutcome.INACTIVE)
        long_ago = datetime.now(UTC) - timedelta(days=365)

        target, model = await _select(HeartbeatProactiveTask(), last_seen=long_ago)

        assert target is None
        model.assert_not_awaited()
        assert _counted("tick", HeartbeatOutcome.INACTIVE) == before + 1

    async def test_nothing_to_decide_on_costs_no_model_call(self) -> None:
        before = _counted("tick", HeartbeatOutcome.NO_CONTEXT)

        target, model = await _select(HeartbeatProactiveTask(), context=HeartbeatContext())

        assert target is None
        model.assert_not_awaited()
        assert _counted("tick", HeartbeatOutcome.NO_CONTEXT) == before + 1

    async def test_a_silence_is_counted_under_the_ground_the_model_named(self) -> None:
        before = _counted("tick", HeartbeatOutcome.BAD_TIMING)
        silence = HeartbeatDecision(action="skip", reason="late", skip_reason="bad_timing")

        target, _ = await _select(HeartbeatProactiveTask(), decision=silence)

        assert target is None
        assert _counted("tick", HeartbeatOutcome.BAD_TIMING) == before + 1

    async def test_a_notification_is_counted_and_handed_on(self) -> None:
        before = _counted("tick", HeartbeatOutcome.NOTIFY)
        notification = HeartbeatDecision(
            action="notify", reason="soon", message_draft="A draft.", priority="high"
        )

        target, _ = await _select(HeartbeatProactiveTask(), decision=notification)

        assert target is not None and target.decision is notification
        assert _counted("tick", HeartbeatOutcome.NOTIFY) == before + 1

    async def test_the_counter_says_what_woke_the_decision(self) -> None:
        """A moment the model declines must be readable apart from a tick it declines."""
        before = _counted("moment", HeartbeatOutcome.ALREADY_COVERED)
        moment = ServedMoment(
            kind="event_followup", headline="It ended.", lines=("x",), guidance="Ask."
        )
        silence = HeartbeatDecision(action="skip", reason="said", skip_reason="already_covered")

        await _select(HeartbeatProactiveTask(moment=moment), decision=silence)

        assert _counted("moment", HeartbeatOutcome.ALREADY_COVERED) == before + 1


class TestADecisionThatCouldNotBeTaken:
    @pytest.mark.parametrize("broken", ["model", "aggregation"])
    async def test_it_is_a_failure_never_a_silence(self, broken: str) -> None:
        before = _counted("tick", HeartbeatOutcome.FAILED)
        failure = RuntimeError("provider down")

        with pytest.raises(ProactiveSelectionError):
            if broken == "model":
                await _select(HeartbeatProactiveTask(), decision=failure)
            else:
                await _select(HeartbeatProactiveTask(), aggregation=failure)

        assert _counted("tick", HeartbeatOutcome.FAILED) == before + 1
