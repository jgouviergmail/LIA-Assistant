"""The observation names the bound and exit reason at the real routing decision."""

import pytest
from langchain_core.messages import AIMessage

from src.core.config import settings
from src.domains.agents.constants import NODE_REACT_FINALIZE
from src.domains.agents.nodes.routing import route_from_react_call_model
from tests.helpers.debug_observation import observing

pytestmark = pytest.mark.unit


def test_effective_allowance_and_ceiling_are_distinct_and_routing_is_unchanged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "react_progress_extension_enabled", False)
    allowance = max(1, settings.react_agent_max_iterations // 2)
    state = {
        "messages": [AIMessage("", tool_calls=[{"id": "call", "name": "alias", "args": {}}])],
        "react_iteration": allowance,
        "react_max_iterations_effective": allowance,
    }
    with observing() as probe:
        probe.visible = False
        hidden = route_from_react_call_model(state)
        assert not probe.events
        probe.visible = True
        assert route_from_react_call_model(state) == hidden == NODE_REACT_FINALIZE
        facts = next(event.data for event in probe.events if event.phase == "react_limit")
        assert facts["iteration_budget"] == allowance
        assert facts["iteration_ceiling"] == settings.react_agent_max_iterations
        assert facts["exit_reason"] == "max_iterations"
