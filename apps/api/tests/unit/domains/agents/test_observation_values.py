"""The turn's own typed facts cross to the panel by their declared fields, never opaque."""

from dataclasses import dataclass

import pytest

from src.core.debug_projection import OPAQUE_MARKER, project_observation
from src.domains.agents.analysis.query_intelligence import QueryIntelligence, UserGoal
from src.domains.agents.domain_schemas import RouterOutput
from src.domains.agents.observation_values import node_value
from src.domains.agents.orchestration.validator import ValidationIssue, ValidationResult
from src.domains.agents.services.planner.planning_result import PlanningResult
from src.domains.agents.services.smart_catalogue_service import FilteredCatalogue
from src.domains.agents.services.streaming.observation import _node_facts
from src.domains.agents.tools.common import ToolErrorCode
from src.infrastructure.observability.debug_values import callback_value

pytestmark = pytest.mark.unit


def _analysis() -> QueryIntelligence:
    return QueryIntelligence(
        original_query="Quels sont mes prochains rendez-vous ?",
        english_query="What are my next appointments?",
        immediate_intent="search",
        immediate_confidence=0.93,
        user_goal=UserGoal.FIND_INFORMATION,
        goal_reasoning="The person wants their agenda.",
        domains=["event"],
        route_to="planner",
    )


def test_the_analysis_and_routing_decision_read_as_their_fields() -> None:
    update = {
        "query_intelligence": _analysis(),
        "routing_history": [
            RouterOutput(
                intention="actionable",
                confidence=0.9,
                context_label="calendar",
                next_node="planner",
                domains=["event"],
                reasoning="Agenda request.",
            )
        ],
    }
    copy, partial = project_observation({"outputs": callback_value(update, node_value)})
    outputs = copy["outputs"]
    assert isinstance(outputs, dict)
    analysis = outputs["query_intelligence"]
    assert isinstance(analysis, dict)
    assert analysis["immediate_intent"] == "search"
    assert analysis["user_goal"] == "find_info"
    assert analysis["domains"] == ["event"]
    history = outputs["routing_history"]
    assert isinstance(history, list) and isinstance(history[0], dict)
    assert history[0]["next_node"] == "planner"
    assert history[0]["reasoning"] == "Agenda request."
    assert partial is False


def test_a_validation_verdict_keeps_each_issue_it_found() -> None:
    verdict = ValidationResult(
        is_valid=False,
        errors=[
            ValidationIssue(
                severity="error",
                code=ToolErrorCode.MISSING_REQUIRED_PARAM,
                message="Parameter 'query' is required",
                step_index=1,
                tool_name="search_events_tool",
            )
        ],
        warnings=[],
        total_cost_usd=0.0,
        total_steps=2,
        requires_hitl=False,
    )
    copy, _ = project_observation({"facts": callback_value(verdict, node_value)})
    facts = copy["facts"]
    assert isinstance(facts, dict)
    errors = facts["errors"]
    assert isinstance(errors, list) and isinstance(errors[0], dict)
    assert errors[0]["message"] == "Parameter 'query' is required"
    assert errors[0]["tool_name"] == "search_events_tool"


def test_a_planning_result_names_its_catalogue_without_copying_every_manifest() -> None:
    catalogue = FilteredCatalogue(
        tools=[{"name": "search_events_tool", "description": "D" * 5_000}],
        tool_count=1,
        token_estimate=1_200,
        domains_included=["event"],
        categories_included=["search"],
    )
    result = PlanningResult(plan=None, success=False, error="no plan", filtered_catalogue=catalogue)
    summary = node_value(result)
    assert isinstance(summary, dict)
    assert summary["error"] == "no plan"
    assert summary["catalogue"] == {
        "tool_count": 1,
        "token_estimate": 1_200,
        "domains": ["event"],
        "categories": ["search"],
        "panic_mode": False,
        "tools": ["search_events_tool"],
    }


@dataclass
class _Foreign:
    """A dataclass declared outside the agents domain stays opaque."""

    secret: str = "kept away"


def test_a_contract_declared_elsewhere_stays_opaque_and_is_said() -> None:
    copy, partial = project_observation({"value": callback_value(_Foreign(), node_value)})
    assert copy == {"value": {OPAQUE_MARKER: "_Foreign"}}
    assert partial is True


def test_a_delivered_node_update_reads_its_typed_facts_too() -> None:
    copy, partial = project_observation(_node_facts({"query_intelligence": _analysis()}, 12.0))
    facts = copy["facts"]
    assert isinstance(facts, dict) and isinstance(facts["query_intelligence"], dict)
    assert facts["query_intelligence"]["route_to"] == "planner"
    assert partial is False
