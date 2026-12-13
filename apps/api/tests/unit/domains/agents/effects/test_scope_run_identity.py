"""An effect is filed under the RUN it belongs to (ADR-263).

Measured on the running instance, 2026-09-04: the first real effect the ledger
ever recorded — a confirmed e-mail draft — was filed with ``run_id`` equal to
the THREAD id. ``scope_from_config`` reads the run from ``config.configurable``,
a HITL resume carries none there, and the fallback is the thread. The row was
perfectly correct and completely unusable: the turn summary looks up BY RUN, so
it found nothing, no message ever carried ``performed_effects``, and the whole
proof surface was invisible for the one path that produces most effects.

The response node HOLDS the authoritative run id — it receives it as an
argument and passes it to the executor. A caller that knows must not be made to
guess, so the scope now takes it.

And the config answers from the plane the service WRITES. ADR-231 moved the run
id to ``metadata``; these tests kept building ``configurable.run_id``, a shape
no writer produces, so they stayed green while production filed every direct
action under the thread — and on 2026-09-22 a pipeline step key collided with
an earlier turn's, and a reminder was served a recorded result instead of being
created. The configs below are the orchestration service's own shape.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

import pytest

from src.domains.agents.effects.scope import (
    later_parts,
    react_call_scope,
    scope_from_config,
    step_effect_key,
)
from tests.helpers.runtime_context import make_runtime_context

pytestmark = [pytest.mark.unit]


def _graph_config(run_id: str | None) -> dict[str, Any]:
    """The config the orchestration service builds (ADR-231)."""
    metadata: dict[str, Any] = {"run_id": run_id} if run_id else {}
    return {"configurable": {"thread_id": "thread-42"}, "metadata": metadata}


def _context(thread_id: str = "thread-42") -> Any:
    return make_runtime_context(
        user_id="u", thread_id=thread_id, execution_mode="react", is_automated_source=False
    )


class TestTheCallerSKnowledgeWins:
    def test_an_explicit_run_id_is_used_even_when_the_config_has_one(self) -> None:
        with patch(
            "src.domains.agents.context.runtime_context.runtime_context_if_running",
            return_value=_context(),
        ):
            scope = scope_from_config(
                _graph_config("from-config"),
                idempotency_key="draft:d1",
                run_id="from-the-caller",
            )

        assert scope.run_id == "from-the-caller"

    def test_the_measured_defect_no_run_in_the_config(self) -> None:
        """A HITL resume: the config carries no run, the caller does."""
        with patch(
            "src.domains.agents.context.runtime_context.runtime_context_if_running",
            return_value=_context(),
        ):
            scope = scope_from_config(
                _graph_config(None), idempotency_key="draft:d1", run_id="the-real-run"
            )

        assert scope.run_id == "the-real-run"
        assert scope.run_id != "thread-42", "filing under the thread makes the row unfindable"


class TestTheFallbacksAreUnchanged:
    def test_the_config_still_answers_when_the_caller_does_not(self) -> None:
        with patch(
            "src.domains.agents.context.runtime_context.runtime_context_if_running",
            return_value=_context(),
        ):
            scope = scope_from_config(_graph_config("from-config"), idempotency_key="step:s1")

        assert scope.run_id == "from-config"

    def test_configurable_is_plumbing_only(self) -> None:
        """Nobody writes a run id there since ADR-231: reading it is a second
        authority on a fact the first one owns."""
        config = {"configurable": {"thread_id": "thread-42", "run_id": "stale"}, "metadata": {}}
        with patch(
            "src.domains.agents.context.runtime_context.runtime_context_if_running",
            return_value=_context(),
        ):
            scope = scope_from_config(config, idempotency_key="step:s1")

        assert scope.run_id == "thread-42"

    def test_the_thread_remains_the_last_resort(self) -> None:
        """A correlation value, never an invented one."""
        with patch(
            "src.domains.agents.context.runtime_context.runtime_context_if_running",
            return_value=_context(),
        ):
            scope = scope_from_config(_graph_config(None), idempotency_key="step:s1")

        assert scope.run_id == "thread-42"

    def test_with_no_context_at_all_it_says_so(self) -> None:
        with patch(
            "src.domains.agents.context.runtime_context.runtime_context_if_running",
            return_value=None,
        ):
            scope = scope_from_config({}, idempotency_key="step:s1")

        assert scope.run_id == "unknown"

    def test_the_react_scope_reads_the_running_graph_s_config(self) -> None:
        """ReAct runs INSIDE the graph, where the run id is always present."""
        with patch(
            "src.domains.agents.context.runtime_context.runtime_context_if_running",
            return_value=_context(),
        ):
            scope = react_call_scope(_graph_config("graph-run"), "call-1", approved=True)

        assert scope.run_id == "graph-run"
        assert scope.approved is True

    def test_the_step_key_stays_run_scoped(self) -> None:
        """Two turns of one thread must not share a step key — the production
        defect of 2026-09-22, where both were keyed on the thread and the second
        reminder was served the first one's recorded result."""
        with patch(
            "src.domains.agents.context.runtime_context.runtime_context_if_running",
            return_value=_context(),
        ):
            first = step_effect_key(_graph_config("run-A"), "step_1")
            second = step_effect_key(_graph_config("run-B"), "step_1")
            replay = step_effect_key(_graph_config("run-A"), "step_1")

        assert first != second
        assert first == replay, "a HITL resume reuses its run id: the replay stays idempotent"
        assert "thread-42" not in first


class TestTheDraftExecutorPassesIt:
    def test_the_executor_hands_its_run_id_to_the_scope(self) -> None:
        """Read from the source: the argument exists and is forwarded.

        A behavioural test would need the whole response node; what matters
        here is that the executor stops rebuilding a fact it was given.
        """
        import inspect

        from src.domains.agents.services import draft_executor

        source = inspect.getsource(draft_executor)
        assert (
            "run_id=run_id," in source
        ), "the draft executor must forward the run id it received to the scope"


class TestALaterPartOfACallClaimsUnderItsOwnKey:
    """ADR-059 (k): a call the person's answer resumed runs AGAIN, as its next part.

    A HITL resume keeps its run id and its call id, so the same key would be served the
    first part's record and the journey would never go on.
    """

    def test_a_resumed_step_and_a_resumed_call_name_their_part(self) -> None:
        with patch(
            "src.domains.agents.context.runtime_context.runtime_context_if_running",
            return_value=_context(),
        ):
            first_step = step_effect_key(_graph_config("run-A"), "step_1")
            with later_parts({"step_1": 2, "call-1": 3}):
                again = step_effect_key(_graph_config("run-A"), "step_1")
                replayed = step_effect_key(_graph_config("run-A"), "step_1")
                beside = step_effect_key(_graph_config("run-A"), "step_2")
                call = react_call_scope(_graph_config("run-A"), "call-1", approved=False)
            after = step_effect_key(_graph_config("run-A"), "step_1")

        assert again == f"{first_step}:part2"
        assert replayed == again, "a replay of the resumed pass stays idempotent"
        assert beside.endswith(":step:step_2"), "a step that was not resumed keeps its key"
        assert call.idempotency_key == "call:call-1:part3"
        assert after == first_step, "the parts end with the pass that resumed them"
