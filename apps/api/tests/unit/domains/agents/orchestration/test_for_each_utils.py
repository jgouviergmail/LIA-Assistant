"""
Tests for FOR_EACH utilities module.

Tests the shared patterns and helper functions used by
dependency_graph.py and parallel_executor.py.
"""

from collections.abc import Mapping
from typing import Any

import pytest

from src.domains.agents.orchestration.for_each_utils import (
    PATTERN_DOLLAR_STEPS,
    PATTERN_FOR_EACH_PROVIDER,
    PATTERN_FOR_EACH_REF,
    PATTERN_ITEM_REF,
    PATTERN_JINJA_STEPS,
    extract_step_references,
    get_for_each_provider_step_id,
    is_for_each_ready_for_expansion,
    items_walked,
    parse_for_each_reference,
    steps_read_by,
)
from src.domains.agents.orchestration.plan_schemas import ExecutionStep, StepType

pytestmark = pytest.mark.unit


class TestPatternForEachRef:
    """Tests for PATTERN_FOR_EACH_REF regex pattern."""

    def test_simple_reference(self) -> None:
        """Test simple step reference parsing."""
        match = PATTERN_FOR_EACH_REF.match("$steps.step_1.places")
        assert match is not None
        assert match.group(1) == "step_1"
        assert match.group(2) == "places"

    def test_nested_field_path(self) -> None:
        """Test reference with nested field path."""
        match = PATTERN_FOR_EACH_REF.match("$steps.get_data.data.items")
        assert match is not None
        assert match.group(1) == "get_data"
        assert match.group(2) == "data.items"

    def test_array_wildcard_suffix(self) -> None:
        """Test reference with [*] wildcard suffix."""
        match = PATTERN_FOR_EACH_REF.match("$steps.search.contacts[*]")
        assert match is not None
        assert match.group(1) == "search"
        assert match.group(2) == "contacts"

    def test_invalid_reference_no_match(self) -> None:
        """Test invalid references don't match."""
        assert PATTERN_FOR_EACH_REF.match("invalid") is None
        assert PATTERN_FOR_EACH_REF.match("$step.foo.bar") is None  # Missing 's'
        assert PATTERN_FOR_EACH_REF.match("steps.foo.bar") is None  # Missing '$'


class TestPatternForEachProvider:
    """Tests for PATTERN_FOR_EACH_PROVIDER regex pattern."""

    def test_extracts_step_id(self) -> None:
        """Test step_id extraction."""
        match = PATTERN_FOR_EACH_PROVIDER.match("$steps.step_1.places")
        assert match is not None
        assert match.group(1) == "step_1"

    def test_works_with_long_paths(self) -> None:
        """Test with longer field paths."""
        match = PATTERN_FOR_EACH_PROVIDER.match("$steps.get_contacts.data.contacts[0]")
        assert match is not None
        assert match.group(1) == "get_contacts"


class TestPatternDollarSteps:
    """Tests for PATTERN_DOLLAR_STEPS regex pattern."""

    def test_with_dot_accessor(self) -> None:
        """Test pattern with dot accessor."""
        matches = PATTERN_DOLLAR_STEPS.findall("$steps.search.contacts")
        assert matches == ["search"]

    def test_with_bracket_accessor(self) -> None:
        """Test pattern with bracket accessor."""
        matches = PATTERN_DOLLAR_STEPS.findall("$steps.search[0]")
        assert matches == ["search"]

    def test_multiple_references(self) -> None:
        """Test multiple references in same string."""
        expr = "$steps.a.x > $steps.b.y"
        matches = PATTERN_DOLLAR_STEPS.findall(expr)
        assert set(matches) == {"a", "b"}


class TestPatternJinjaSteps:
    """Tests for PATTERN_JINJA_STEPS regex pattern."""

    def test_jinja_for_loop(self) -> None:
        """Test Jinja for loop reference."""
        template = "{% for g in steps.group.groups %}"
        matches = PATTERN_JINJA_STEPS.findall(template)
        assert matches == ["group"]

    def test_jinja_expression(self) -> None:
        """Test Jinja expression reference."""
        template = "{{ steps.data.value }}"
        matches = PATTERN_JINJA_STEPS.findall(template)
        assert matches == ["data"]

    def test_does_not_match_dollar_steps(self) -> None:
        """Test that $steps doesn't match (negative lookbehind)."""
        expr = "$steps.search.contacts"
        matches = PATTERN_JINJA_STEPS.findall(expr)
        assert matches == []


class TestPatternItemRef:
    """Tests for PATTERN_ITEM_REF regex pattern."""

    def test_simple_item(self) -> None:
        """Test simple $item reference."""
        matches = PATTERN_ITEM_REF.findall("$item")
        assert matches == ["$item"]

    def test_item_with_field(self) -> None:
        """Test $item.field reference."""
        matches = PATTERN_ITEM_REF.findall("$item.email")
        assert matches == ["$item.email"]

    def test_item_with_nested_field(self) -> None:
        """Test $item.field.subfield reference."""
        matches = PATTERN_ITEM_REF.findall("$item.contact.email")
        assert matches == ["$item.contact.email"]

    def test_item_with_index_in_field(self) -> None:
        """Test $item.field[0] reference (index must be after dot)."""
        matches = PATTERN_ITEM_REF.findall("$item.contacts[0]")
        assert matches == ["$item.contacts[0]"]

    def test_direct_index_captures_base_only(self) -> None:
        """Test $item[0] captures only $item (regex requires dot before index)."""
        # The pattern requires a dot before any segment, so $item[0] only captures $item
        matches = PATTERN_ITEM_REF.findall("$item[0]")
        assert matches == ["$item"]


class TestParseForEachReference:
    """Tests for parse_for_each_reference function."""

    def test_simple_reference(self) -> None:
        """Test parsing simple reference."""
        step_id, field_path = parse_for_each_reference("$steps.step_1.places")
        assert step_id == "step_1"
        assert field_path == "places"

    def test_nested_field_path(self) -> None:
        """Test parsing nested field path."""
        step_id, field_path = parse_for_each_reference("$steps.get_events.events")
        assert step_id == "get_events"
        assert field_path == "events"

    def test_with_wildcard(self) -> None:
        """Test parsing reference with [*] suffix."""
        step_id, field_path = parse_for_each_reference("$steps.search.contacts[*]")
        assert step_id == "search"
        assert field_path == "contacts"

    def test_invalid_returns_none(self) -> None:
        """Test invalid reference returns None tuple."""
        step_id, field_path = parse_for_each_reference("invalid")
        assert step_id is None
        assert field_path is None

    def test_empty_string(self) -> None:
        """Test empty string returns None tuple."""
        step_id, field_path = parse_for_each_reference("")
        assert step_id is None
        assert field_path is None


class TestGetForEachProviderStepId:
    """Tests for get_for_each_provider_step_id function."""

    def test_extracts_step_id(self) -> None:
        """Test extraction of step_id."""
        result = get_for_each_provider_step_id("$steps.step_1.places")
        assert result == "step_1"

    def test_complex_step_id(self) -> None:
        """Test with underscores in step_id."""
        result = get_for_each_provider_step_id("$steps.get_contacts_v2.contacts")
        assert result == "get_contacts_v2"

    def test_invalid_returns_none(self) -> None:
        """Test invalid reference returns None."""
        assert get_for_each_provider_step_id("invalid") is None
        assert get_for_each_provider_step_id("steps.foo.bar") is None
        assert get_for_each_provider_step_id("") is None


class TestExtractStepReferences:
    """Tests for extract_step_references function."""

    def test_single_dollar_reference(self) -> None:
        """Test extraction of single $steps reference."""
        refs = extract_step_references("$steps.search.contacts[0].email")
        assert refs == {"search"}

    def test_multiple_dollar_references(self) -> None:
        """Test extraction of multiple $steps references."""
        refs = extract_step_references("$steps.a.x > $steps.b.y")
        assert refs == {"a", "b"}

    def test_jinja_reference(self) -> None:
        """Test extraction of Jinja template reference."""
        refs = extract_step_references("{% for g in steps.group.groups %}")
        assert refs == {"group"}

    def test_mixed_references(self) -> None:
        """Test extraction of mixed $steps and Jinja references."""
        expr = "$steps.a.x and {{ steps.b.y }}"
        refs = extract_step_references(expr)
        assert refs == {"a", "b"}

    def test_no_references(self) -> None:
        """Test empty set when no references."""
        refs = extract_step_references("just some text")
        assert refs == set()

    def test_empty_string(self) -> None:
        """Test empty string returns empty set."""
        refs = extract_step_references("")
        assert refs == set()


class TestStepsReadBy:
    """Every place a step names another step's result (one reader for the graph and the holds)."""

    @pytest.mark.parametrize(
        ("fields", "read"),
        [
            pytest.param(
                {"parameters": {"to": "$steps.people.contacts[0].email"}},
                {"people"},
                id="parameter",
            ),
            pytest.param(
                {"parameters": {"body": {"lines": ["{{ steps.weather.text }}"]}}},
                {"weather"},
                id="nested template",
            ),
            pytest.param({"for_each": "$steps.events.events"}, {"events"}, id="the list it walks"),
            pytest.param(
                {"for_each": "$steps.events.events", "parameters": {"note": "$steps.weather.text"}},
                {"events", "weather"},
                id="the list and a parameter",
            ),
            pytest.param({"parameters": {"query": "the steps.of the day"}}, set(), id="words"),
            pytest.param({}, set(), id="nothing"),
        ],
    )
    def test_a_tool_step(self, fields: dict[str, Any], read: set[str]) -> None:
        step = ExecutionStep(
            step_id="s", step_type=StepType.TOOL, agent_name="a", tool_name="t", **fields
        )

        assert steps_read_by(step) == read

    def test_a_condition(self) -> None:
        step = ExecutionStep(
            step_id="s", step_type=StepType.CONDITIONAL, condition="len($steps.events.events) > 0"
        )

        assert steps_read_by(step) == {"events"}


class TestItemsWalked:
    """The list a loop walks is the value a parameter of the plan would read."""

    COMPLETED: Mapping[str, dict[str, Any]] = {
        "events": {
            "events": [{"id": "e1"}, {"id": "e2"}],
            "found": {"rooms": ["r1", "r2", "r3"]},
            "contacts": [{"emails": ["a", "b"]}, {"emails": ["c"]}],
            "none": [],
            "null": None,
            "one": {"id": "e1"},
            "word": "Lyon",
            "blank": "",
            "zero": 0,
        },
        "refused": {"success": False, "error": "refused", "error_code": "UNAUTHORIZED"},
    }

    @pytest.mark.parametrize(
        ("reference", "items"),
        [
            pytest.param("$steps.events.events", [{"id": "e1"}, {"id": "e2"}], id="a list"),
            pytest.param(
                "$steps.events.events[*]", [{"id": "e1"}, {"id": "e2"}], id="a starred list"
            ),
            pytest.param("$steps.events.found.rooms", ["r1", "r2", "r3"], id="a nested list"),
            pytest.param("$steps.events.contacts[0].emails", ["a", "b"], id="the list of one item"),
            pytest.param("$steps.events.one", [{"id": "e1"}], id="one object is one item"),
            pytest.param("$steps.events.word", ["Lyon"], id="one value is one item"),
            pytest.param("$steps.events.none", [], id="an empty list"),
            pytest.param("$steps.events.null", [], id="a null: the source found nothing"),
            pytest.param("$steps.events.blank", [], id="a blank text"),
            pytest.param("$steps.events.zero", [], id="a zero"),
        ],
    )
    def test_what_it_walks(self, reference: str, items: list[Any]) -> None:
        assert items_walked(reference, dict(self.COMPLETED)) == items

    @pytest.mark.parametrize(
        "reference",
        [
            pytest.param("$steps.events.meetings", id="a field the source did not return"),
            pytest.param("$steps.events.found.beds", id="a nested one"),
            pytest.param("$steps.events.contacts[*].emails", id="several lists at once"),
            pytest.param("$steps.events.contacts[7].emails", id="an item past the end"),
            pytest.param("$steps.later.events", id="a step that has not run"),
            pytest.param("$steps.refused.events", id="a step that failed"),
            pytest.param("$steps.events", id="a whole step"),
            pytest.param("events", id="no reference"),
            pytest.param("", id="blank"),
        ],
    )
    def test_nothing_it_can_read_is_not_an_empty_list(self, reference: str) -> None:
        assert items_walked(reference, dict(self.COMPLETED)) is None

    def test_a_loop_is_ready_once_its_list_can_be_read(self) -> None:
        loop = ExecutionStep(
            step_id="routes",
            step_type=StepType.TOOL,
            agent_name="a",
            tool_name="t",
            for_each="$steps.events.none",
        )

        assert is_for_each_ready_for_expansion(loop, dict(self.COMPLETED)), "empty, but read"
        assert not is_for_each_ready_for_expansion(loop, {})
        assert not is_for_each_ready_for_expansion(
            loop.model_copy(update={"for_each": None}), dict(self.COMPLETED)
        )
