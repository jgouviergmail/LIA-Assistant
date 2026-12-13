"""Steps sharing an exclusive scope never run in one wave; the others keep running together (M1)."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from src.core.constants import BROWSER_EXCLUSIVE_SCOPE
from src.domains.agents.browser.catalogue_manifests import browser_task_catalogue_manifest
from src.domains.agents.orchestration import step_scopes
from src.domains.agents.orchestration.dependency_graph import DependencyGraph
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType
from src.domains.agents.orchestration.step_scopes import exclusive_scope_of, one_per_scope

pytestmark = pytest.mark.unit


def _plan(tools: dict[str, str]) -> ExecutionPlan:
    steps = [
        ExecutionStep(
            step_id=step_id,
            step_type=StepType.TOOL,
            tool_name=tool,
            agent_name="a",
            depends_on=[],
        )
        for step_id, tool in tools.items()
    ]
    return ExecutionPlan(
        user_id="user", session_id="session", steps=steps, execution_mode="parallel"
    )


@pytest.fixture
def scopes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Browser tasks share the session scope; any other tool has none."""

    def scope_of(step: ExecutionStep) -> str | None:
        return BROWSER_EXCLUSIVE_SCOPE if step.tool_name == "browser_task_tool" else None

    monkeypatch.setattr(step_scopes, "exclusive_scope_of", scope_of)


def _waves(plan: ExecutionPlan) -> list[set[str]]:
    """The waves the executor would run, wave after wave, everything succeeding."""
    graph = DependencyGraph(plan)
    steps_by_id = {step.step_id: step for step in plan.steps}
    completed: set[str] = set()
    waves = []
    while wave := one_per_scope(graph.get_next_wave(completed=completed), steps_by_id):
        waves.append(wave)
        completed |= wave
    return waves


def test_two_browser_tasks_of_one_wave_run_one_after_the_other(scopes: None) -> None:
    plan = _plan({"s1": "browser_task_tool", "s2": "browser_task_tool", "s3": "get_weather_tool"})

    assert _waves(plan) == [{"s1", "s3"}, {"s2"}]


def test_steps_without_a_shared_scope_still_run_together(scopes: None) -> None:
    plan = _plan({"s1": "browser_task_tool", "s2": "get_weather_tool", "s3": "search_emails_tool"})

    assert _waves(plan) == [{"s1", "s2", "s3"}]


def test_the_browser_task_declares_the_session_scope() -> None:
    assert browser_task_catalogue_manifest.exclusive_scope == BROWSER_EXCLUSIVE_SCOPE


def test_a_step_that_is_no_tool_has_no_scope() -> None:
    step = MagicMock(step_type=StepType.CONDITIONAL, tool_name=None)

    assert exclusive_scope_of(step) is None
