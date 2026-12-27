"""What the count of a loop's items is worked out from: its reference, and its source's needs.

The count itself is held where the person approves it
(``tests/unit/domains/agents/nodes/test_for_each_measured_approval.py``), and the list a loop
walks where it is read (``tests/unit/domains/agents/orchestration/test_for_each_utils.py``).
"""

from src.domains.agents.orchestration.dependency_graph import DependencyGraph
from src.domains.agents.orchestration.for_each_utils import (
    get_for_each_provider_step_id,
    parse_for_each_reference,
)
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType


class TestForEachReferenceHelpers:
    """Tests for FOR_EACH reference parsing helpers."""

    def test_parse_for_each_reference_simple(self):
        """Parse simple reference like $steps.get_events.events."""
        step_id, field_path = parse_for_each_reference("$steps.get_events.events")
        assert step_id == "get_events"
        assert field_path == "events"

    def test_parse_for_each_reference_nested_path(self):
        """Parse reference with nested path like $steps.get_data.data.items."""
        step_id, field_path = parse_for_each_reference("$steps.get_data.data.items")
        assert step_id == "get_data"
        assert field_path == "data.items"

    def test_parse_for_each_reference_with_array_suffix(self):
        """Parse reference with [*] suffix like $steps.get_contacts.contacts[*]."""
        step_id, field_path = parse_for_each_reference("$steps.get_contacts.contacts[*]")
        assert step_id == "get_contacts"
        assert field_path == "contacts"

    def test_parse_for_each_reference_invalid(self):
        """Invalid reference returns None, None."""
        step_id, field_path = parse_for_each_reference("invalid")
        assert step_id is None
        assert field_path is None

    def test_get_for_each_provider_step_id(self):
        """Extract provider step_id from reference."""
        assert get_for_each_provider_step_id("$steps.get_events.events") == "get_events"
        assert get_for_each_provider_step_id("$steps.fetch_data.data") == "fetch_data"
        assert get_for_each_provider_step_id("invalid") is None


class TestDependencyGraphGetAllDependencies:
    """Tests for DependencyGraph.get_all_dependencies method."""

    def test_get_all_dependencies_no_deps(self):
        """Step with no dependencies returns empty set."""
        plan = ExecutionPlan(
            plan_id="test",
            user_id="user",
            steps=[
                ExecutionStep(
                    step_id="step_a",
                    step_type=StepType.TOOL,
                    agent_name="agent",
                    tool_name="tool_a",
                )
            ],
        )
        graph = DependencyGraph(plan)

        deps = graph.get_all_dependencies("step_a")
        assert deps == set()

    def test_get_all_dependencies_direct_dep(self):
        """Step with direct dependency."""
        plan = ExecutionPlan(
            plan_id="test",
            user_id="user",
            steps=[
                ExecutionStep(
                    step_id="step_a",
                    step_type=StepType.TOOL,
                    agent_name="agent",
                    tool_name="tool_a",
                ),
                ExecutionStep(
                    step_id="step_b",
                    step_type=StepType.TOOL,
                    agent_name="agent",
                    tool_name="tool_b",
                    depends_on=["step_a"],
                ),
            ],
        )
        graph = DependencyGraph(plan)

        deps = graph.get_all_dependencies("step_b")
        assert deps == {"step_a"}

    def test_get_all_dependencies_transitive(self):
        """Transitive dependencies: A → B → C."""
        plan = ExecutionPlan(
            plan_id="test",
            user_id="user",
            steps=[
                ExecutionStep(
                    step_id="step_a",
                    step_type=StepType.TOOL,
                    agent_name="agent",
                    tool_name="tool_a",
                ),
                ExecutionStep(
                    step_id="step_b",
                    step_type=StepType.TOOL,
                    agent_name="agent",
                    tool_name="tool_b",
                    depends_on=["step_a"],
                ),
                ExecutionStep(
                    step_id="step_c",
                    step_type=StepType.TOOL,
                    agent_name="agent",
                    tool_name="tool_c",
                    depends_on=["step_b"],
                ),
            ],
        )
        graph = DependencyGraph(plan)

        deps = graph.get_all_dependencies("step_c")
        assert deps == {"step_a", "step_b"}
