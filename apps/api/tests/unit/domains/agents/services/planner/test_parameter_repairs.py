"""What a plan writes in a form its tool refuses is repaired when nothing of it is in doubt.

Same doctrine as the numeric bounds (``parameter_bounds``, ADR-184): what is mechanically
repairable is repaired when the plan is built, before validation, and counted.

**An array reference wrapped in an array.** Measured 2026-12-24 on the pipeline's own
planner, two plans of two: the chain that lists documents, transcribes them and builds a
page on the dataset was written ``document_ids: ["$steps.step_2.document_ids"]``. The
planner is told to wrap a SCALAR reference in an array, and wrapped the array reference
too: resolved, the parameter held an array inside an array, the transcription refused it
(``INVALID_INPUT``), and the page was never made.

**A null for « not provided ».** ``"filename": null`` on a parameter whose tool takes a
string is refused with its step, where leaving the parameter out gives the tool its default.
"""

from __future__ import annotations

from typing import Any, Literal

import pytest
from prometheus_client import REGISTRY
from pydantic import ValidationError

from src.domains.agents.documents.dataset_manifest import (
    extract_documents_data_catalogue_manifest,
)
from src.domains.agents.documents.list_manifest import list_user_documents_catalogue_manifest
from src.domains.agents.documents.read_manifest import read_user_document_catalogue_manifest
from src.domains.agents.orchestration.plan_schemas import ExecutionStep, StepType
from src.domains.agents.registry.agent_registry import AgentRegistry
from src.domains.agents.registry.catalogue import (
    CostProfile,
    OutputFieldSchema,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
    ToolManifestNotFound,
)
from src.domains.agents.registry.catalogue_loader import initialize_catalogue
from src.domains.agents.services.planner.parameter_repairs import (
    repair_parameters,
    step_as_written,
)
from src.domains.agents.tools.tool_registry import ensure_tools_loaded, get_tool

pytestmark = pytest.mark.unit

LISTED = "$steps.step_1.document_ids"


def _manifest(
    name: str,
    parameters: list[ParameterSchema],
    mcp_origin: Literal["admin", "user"] | None = None,
) -> ToolManifest:
    return ToolManifest(
        name=name,
        agent="test_agent",
        description="A tool of this test.",
        parameters=parameters,
        outputs=[OutputFieldSchema(path="rows", type="array", description="Rows of values")],
        cost=CostProfile(),
        permissions=PermissionProfile(),
        mcp_origin=mcp_origin,
    )


#: A tool whose parameter takes rows, each an array: one wrapped reference is ONE row.
TABLE = _manifest(
    "write_table_tool",
    [
        ParameterSchema(
            name="rows",
            type="array",
            required=True,
            description="The rows, each an array of cells",
            schema={"type": "array", "items": {"type": "array", "items": {"type": "string"}}},
        ),
        # Nothing says what its items are: nothing says a wrapped array is wrong.
        ParameterSchema(name="tags", type="array", required=False, description="Free tags"),
    ],
)
_ISSUE = [
    ParameterSchema(name="issue", type="string", required=True, description="Which issue"),
    ParameterSchema(name="assignee", type="string", required=False, description="Who has it"),
]
NATIVE_ISSUE = _manifest("update_issue_tool", _ISSUE)
MCP_ISSUE = _manifest("mcp_update_issue", _ISSUE, mcp_origin="user")


class _Registry:
    """The manifests of this test, as the planner's own source hands them."""

    def __init__(self) -> None:
        self._manifests = {
            manifest.name: manifest
            for manifest in (
                list_user_documents_catalogue_manifest,
                extract_documents_data_catalogue_manifest,
                read_user_document_catalogue_manifest,
                TABLE,
                NATIVE_ISSUE,
                MCP_ISSUE,
            )
        }

        self.asked: list[object] = []

    def get_tool_manifest(self, name: str) -> ToolManifest:
        self.asked.append(name)
        try:
            return self._manifests[name]
        except KeyError:
            raise ToolManifestNotFound(name) from None


def _step(step_id: str, tool_name: str, **parameters: Any) -> ExecutionStep:
    return ExecutionStep(
        step_id=step_id,
        step_type=StepType.TOOL,
        tool_name=tool_name,
        agent_name="test_agent",
        parameters=parameters,
    )


def _repaired(*steps: ExecutionStep) -> list[dict[str, Any]]:
    listed = _step("step_1", "list_user_documents_tool", subject="the evaluation sheets")
    plan = [listed, *steps]
    repair_parameters(plan, _Registry())
    return [step.parameters for step in plan[1:]]


def _counted() -> dict[str, float]:
    return {
        repair: REGISTRY.get_sample_value("planner_parameter_repairs_total", {"repair": repair})
        or 0.0
        for repair in ("wrapped_array", "null_omitted", "step_field")
    }


class TestAnArrayReferenceWrappedInAnArray:
    @pytest.mark.parametrize(
        "tool_name", ["extract_documents_data_tool", "read_user_document_tool"]
    )
    def test_is_passed_as_it_is(self, tool_name: str) -> None:
        before = _counted()

        (parameters,) = _repaired(_step("step_2", tool_name, document_ids=[LISTED], purpose="x"))

        assert parameters == {"document_ids": LISTED, "purpose": "x"}
        assert _counted() == before | {"wrapped_array": before["wrapped_array"] + 1}

    def test_whatever_result_declared_an_array_it_reads(self) -> None:
        # A parameter of plain values can never take an array as ONE item: a lone array
        # reference in it is the array, and its tool judges the items it holds.
        (parameters,) = _repaired(
            _step("step_2", "extract_documents_data_tool", document_ids=["$steps.step_1.documents"])
        )

        assert parameters == {"document_ids": "$steps.step_1.documents"}

    def test_however_the_plan_spells_it(self) -> None:
        (parameters,) = _repaired(
            _step(
                "step_2",
                "extract_documents_data_tool",
                document_ids=["  {{ steps.step_1.document_ids }} "],
            )
        )

        assert parameters == {"document_ids": LISTED}

    @pytest.mark.parametrize(
        "written",
        [
            # A scalar reference is what the planner is told to wrap: an item, a field of an
            # item, a count.
            ["$steps.step_1.documents[0].document_id"],
            ["$steps.step_1.document_ids[0]"],
            ["$steps.step_1.returned"],
            # A result the listing does not declare: nothing says it is an array.
            ["$steps.step_1.whatever"],
            # Several items: which arrays to join is not this repair's to decide.
            [LISTED, "$steps.step_1.documents[0].document_id"],
            [LISTED, LISTED],
            # Values, a bare reference, a composed text.
            ["8f14e45f-ceea-467f-9a36-dcf3c1a6e0f1"],
            LISTED,
            [f"ids: {LISTED}"],
            [],
            # What is no array at all, whatever the model wrote there.
            5,
            {"only": LISTED},
        ],
    )
    def test_anything_else_is_left_as_the_plan_wrote_it(self, written: object) -> None:
        before = _counted()

        (parameters,) = _repaired(
            _step("step_2", "extract_documents_data_tool", document_ids=written)
        )

        assert parameters == {"document_ids": written}
        assert _counted() == before

    def test_a_parameter_whose_items_are_arrays_keeps_the_wrapping(self) -> None:
        wrapped = ["$steps.step_1.document_ids"]

        (parameters,) = _repaired(_step("step_2", "write_table_tool", rows=wrapped, tags=wrapped))

        # One reference wrapped is one row; and nothing says what a tag is.
        assert parameters == {"rows": wrapped, "tags": wrapped}

    def test_a_reference_to_a_step_nobody_knows_is_left_alone(self) -> None:
        written = ["$steps.step_9.document_ids"]

        (parameters,) = _repaired(
            _step("step_2", "extract_documents_data_tool", document_ids=written)
        )

        assert parameters == {"document_ids": written}

    def test_a_step_that_reads_an_array_from_a_tool_nobody_knows_is_left_alone(self) -> None:
        plan = [
            _step("step_1", "a_tool_no_manifest_names"),
            _step("step_2", "extract_documents_data_tool", document_ids=[LISTED]),
        ]

        repair_parameters(plan, _Registry())

        assert plan[1].parameters == {"document_ids": [LISTED]}


class TestANullForNotProvided:
    def test_is_left_out_of_an_optional_parameter(self) -> None:
        before = _counted()

        (parameters,) = _repaired(
            _step("step_2", "update_issue_tool", issue="ISSUE-1", assignee=None)
        )

        assert parameters == {"issue": "ISSUE-1"}
        assert _counted() == before | {"null_omitted": before["null_omitted"] + 1}

    def test_stays_on_a_required_one_for_the_validator_to_report(self) -> None:
        before = _counted()

        (parameters,) = _repaired(_step("step_2", "update_issue_tool", issue=None))

        assert parameters == {"issue": None}
        assert _counted() == before

    def test_stays_on_an_mcp_tool_whose_adapter_knows_what_a_server_reads_in_it(self) -> None:
        # « Nobody has it any more » is what a null assignee says to a server that takes one.
        (parameters,) = _repaired(
            _step("step_2", "mcp_update_issue", issue="ISSUE-1", assignee=None)
        )

        assert parameters == {"issue": "ISSUE-1", "assignee": None}

    def test_stays_on_an_option_no_manifest_declares_for_the_executor_to_drop(self) -> None:
        (parameters,) = _repaired(
            _step("step_2", "update_issue_tool", issue="ISSUE-1", invented=None)
        )

        assert parameters == {"issue": "ISSUE-1", "invented": None}

    @pytest.mark.parametrize("empty", ["", 0, False, [], {}, "null"])
    def test_another_empty_value_is_a_value(self, empty: object) -> None:
        (parameters,) = _repaired(
            _step("step_2", "update_issue_tool", issue="ISSUE-1", assignee=empty)
        )

        assert parameters == {"issue": "ISSUE-1", "assignee": empty}

    def test_no_native_tool_reads_in_it_anything_but_its_default(self) -> None:
        """What makes leaving it out safe, held over every registered tool.

        A tool whose optional parameter took a null as an order of its own (« clear it »)
        would lose that order here, in silence.
        """
        registry = AgentRegistry()
        initialize_catalogue(registry)
        ensure_tools_loaded()
        read, meaningful = 0, []
        for manifest in registry.list_tool_manifests():
            tool = get_tool(manifest.name)
            if tool is None or manifest.mcp_origin is not None:
                continue
            schema = tool.get_input_schema()
            for parameter in manifest.parameters:
                field = schema.model_fields.get(parameter.name)
                if parameter.required or field is None:
                    continue
                read += 1
                default = field.get_default(call_default_factory=True)
                if default in (None, ""):
                    continue  # A null is this default, spelled another way.
                try:
                    schema.__pydantic_validator__.validate_assignment(
                        schema.model_construct(), parameter.name, None
                    )
                except ValidationError:
                    continue
                meaningful.append(f"{manifest.name}.{parameter.name}")

        assert read > 100, "the registry was not read"
        assert meaningful == []


def test_both_repairs_of_one_step_are_made_and_counted_apart() -> None:
    before = _counted()

    (parameters,) = _repaired(
        _step("step_2", "extract_documents_data_tool", document_ids=[LISTED], dataset=None)
    )

    assert parameters == {"document_ids": LISTED}
    made = {repair: count - before[repair] for repair, count in _counted().items()}
    assert made == {"wrapped_array": 1, "null_omitted": 1, "step_field": 0}


@pytest.mark.parametrize("empty", [None, "", 0, []])
def test_a_field_of_the_step_left_empty_is_no_repair(empty: object) -> None:
    """A repair counted for nothing said would hide the ones that changed a plan."""
    before = _counted()

    read = step_as_written({"id": "step_1", "timeout_seconds": empty, "for_each_max": empty})

    assert (read["timeout_seconds"], read["for_each_max"]) == (None, None)
    assert _counted() == before


def test_a_field_of_the_step_in_another_form_is_counted() -> None:
    before = _counted()

    step_as_written({"id": "step_1", "timeout_seconds": "60", "for_each_max": 7.5})

    assert _counted() == before | {"step_field": before["step_field"] + 2}


def test_the_mapping_the_planner_wrote_is_never_changed_in_place() -> None:
    written = {"document_ids": [LISTED], "purpose": "x", "dataset": None}
    step = _step("step_2", "extract_documents_data_tool")
    step.parameters = written

    _repaired(step)

    assert step.parameters == {"document_ids": LISTED, "purpose": "x"}
    assert written == {"document_ids": [LISTED], "purpose": "x", "dataset": None}


def test_a_step_of_no_tool_asks_for_no_manifest() -> None:
    registry = _Registry()
    branch = ExecutionStep(
        step_id="step_1",
        step_type=StepType.CONDITIONAL,
        agent_name="test_agent",
        condition="$steps.step_0.total > 0",
        on_success="step_2",
        on_fail="step_3",
    )

    repair_parameters([branch], registry)

    assert registry.asked == []


def test_a_step_of_a_tool_nobody_knows_is_left_alone() -> None:
    written = {"document_ids": [LISTED], "filename": None}

    (parameters,) = _repaired(_step("step_2", "a_tool_no_manifest_names", **written))

    assert parameters == written
