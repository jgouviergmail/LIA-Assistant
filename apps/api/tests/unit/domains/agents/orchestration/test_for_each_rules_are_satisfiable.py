"""What the loop rules demand, a plan can hold (ADR-184).

Read on 2026-12-25, while the whole-documents chain was reviewed: three demands no plan
could satisfy, each of which ended in refused plans, then in a question to the person.

- « For all »: the analysis writes ``CARDINALITY_ALL`` and the rule compared the cap with a
  copy of that constant holding another value (lost when the rules left
  ``semantic_validator``, v1.27.7). Every loop asked « for all » was told to raise a cap the
  schema bounds far below the number it was compared with.
- A number beyond the most a plan may write was demanded as it was.
- N calls of one tool fed by one step were told to iterate over a collection GUESSED from
  the parent's name (``items`` when nothing matched), with a parameter written for one tool
  and dictated to all — even when the parent produces no collection, and even when the calls
  differ: the PDF and the spreadsheet of one dataset were taken for two items of a list.

A correction is judged here by what it is for: applied, the plan is accepted.
"""

from __future__ import annotations

import pytest

from src.core.config import settings
from src.core.constants import CARDINALITY_ALL
from src.domains.agents.document_generation.catalogue_manifests import (
    generate_document_catalogue_manifest,
)
from src.domains.agents.documents.catalogue_manifests import (
    search_user_documents_catalogue_manifest,
)
from src.domains.agents.documents.dataset_manifest import (
    extract_documents_data_catalogue_manifest,
)
from src.domains.agents.documents.list_manifest import list_user_documents_catalogue_manifest
from src.domains.agents.documents.read_manifest import read_user_document_catalogue_manifest
from src.domains.agents.google_contacts.catalogue_manifests import get_contacts_catalogue_manifest
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType
from src.domains.agents.orchestration.semantic_validator import (
    SemanticIssueType,
    validate_for_each_patterns,
)
from src.domains.agents.registry import AgentRegistry
from src.domains.agents.registry.catalogue import CostProfile, PermissionProfile, ToolManifest

pytestmark = pytest.mark.unit

#: A read that returns one value and declares no list: nothing to walk.
_ONE_VALUE = ToolManifest(
    name="read_the_clock_tool",
    agent="clock_agent",
    description="The time in one place.",
    parameters=[],
    outputs=[],
    cost=CostProfile(),
    permissions=PermissionProfile(),
    mutation_policy="read",
)


@pytest.fixture(autouse=True)
def _catalogue_loaded(monkeypatch: pytest.MonkeyPatch) -> None:
    """The production declarations, on a registry of this test's own."""
    registry = AgentRegistry()
    for manifest in (
        search_user_documents_catalogue_manifest,
        list_user_documents_catalogue_manifest,
        read_user_document_catalogue_manifest,
        extract_documents_data_catalogue_manifest,
        generate_document_catalogue_manifest,
        get_contacts_catalogue_manifest,
        _ONE_VALUE,
    ):
        registry.register_tool_manifest(manifest)
    monkeypatch.setattr("src.domains.agents.registry.agent_registry._global_registry", registry)


def _step(step_id: str, tool_name: str, *after: str, **parameters: object) -> ExecutionStep:
    return ExecutionStep(
        step_id=step_id,
        step_type=StepType.TOOL,
        tool_name=tool_name,
        agent_name="test_agent",
        parameters=parameters,
        depends_on=list(after),
    )


def _plan(*steps: ExecutionStep) -> ExecutionPlan:
    return ExecutionPlan(plan_id="test", user_id="test_user", steps=list(steps))


LISTED = _step("step_1", "list_user_documents_tool", subject="the minutes of the board")


def _loop(cap: int) -> ExecutionStep:
    return ExecutionStep(
        step_id="step_2",
        step_type=StepType.TOOL,
        tool_name="read_user_document_tool",
        agent_name="test_agent",
        parameters={"document_ids": ["$item.document_id"]},
        depends_on=["step_1"],
        for_each="$steps.step_1.documents",
        for_each_max=cap,
    )


def _asking(count: int | None) -> dict[str, object]:
    return {
        "for_each_detected": True,
        "for_each_collection_key": "documents",
        "cardinality_magnitude": count,
    }


class TestTheNumberALoopIsHeldTo:
    @pytest.mark.parametrize(
        "cap", [settings.for_each_max_default, settings.for_each_max_hard_limit]
    )
    def test_a_loop_asked_for_all_is_accepted_whatever_its_cap(self, cap: int) -> None:
        verdict = validate_for_each_patterns(_plan(LISTED, _loop(cap)), _asking(CARDINALITY_ALL))

        assert verdict == (True, None, None)

    def test_a_number_above_the_cap_is_still_demanded(self) -> None:
        wanted = settings.for_each_max_default + 5

        is_valid, feedback, issue = validate_for_each_patterns(
            _plan(LISTED, _loop(settings.for_each_max_default)), _asking(wanted)
        )

        assert (is_valid, issue) == (False, SemanticIssueType.FOR_EACH_MAX_EXCEEDED)
        assert feedback is not None and f'"for_each_max": {wanted}' in feedback
        assert validate_for_each_patterns(_plan(LISTED, _loop(wanted)), _asking(wanted))[0]

    def test_a_number_beyond_what_a_plan_may_write_is_demanded_as_the_most_it_may(self) -> None:
        most = settings.for_each_max_hard_limit
        wanted = most + 50

        is_valid, feedback, issue = validate_for_each_patterns(
            _plan(LISTED, _loop(settings.for_each_max_default)), _asking(wanted)
        )

        assert (is_valid, issue) == (False, SemanticIssueType.FOR_EACH_MAX_EXCEEDED)
        assert feedback is not None and f'"for_each_max": {most}' in feedback
        assert validate_for_each_patterns(_plan(LISTED, _loop(most)), _asking(wanted)) == (
            True,
            None,
            None,
        )


class TestSeveralCallsOfOneTool:
    def test_items_read_one_by_one_are_told_the_collection_their_parent_declares(self) -> None:
        plan = _plan(
            LISTED,
            *(
                _step(
                    f"step_{position + 2}",
                    "read_user_document_tool",
                    "step_1",
                    document_ids=[f"$steps.step_1.documents[{position}].document_id"],
                )
                for position in range(3)
            ),
        )

        is_valid, feedback, issue = validate_for_each_patterns(plan)

        assert (is_valid, issue) == (False, SemanticIssueType.CARDINALITY_MISMATCH)
        assert feedback is not None
        assert '"for_each": "$steps.step_1.documents"' in feedback
        assert '"for_each_max": 3' in feedback
        # Neither a key nobody produces, nor a parameter this tool does not have.
        assert "$steps.step_1.items" not in feedback
        assert "destination" not in feedback

    def test_the_collection_named_is_the_one_the_calls_read(self) -> None:
        # The listing declares ``documents`` first: the calls read ``document_ids``.
        plan = _plan(
            LISTED,
            *(
                _step(
                    f"step_{position + 2}",
                    "read_user_document_tool",
                    "step_1",
                    document_ids=[f"$steps.step_1.document_ids[{position}]"],
                )
                for position in range(2)
            ),
        )

        _is_valid, feedback, _issue = validate_for_each_patterns(plan)

        assert feedback is not None and '"for_each": "$steps.step_1.document_ids"' in feedback

    def test_items_read_one_by_one_are_an_iteration_whatever_else_differs(self) -> None:
        plan = _plan(
            LISTED,
            *(
                _step(
                    f"step_{position + 2}",
                    "search_user_documents_tool",
                    "step_1",
                    query=question,
                    document_ids=[f"$steps.step_1.documents[{position}].document_id"],
                )
                for position, question in enumerate(("the first vote", "the second vote"))
            ),
        )

        assert validate_for_each_patterns(plan)[2] == SemanticIssueType.CARDINALITY_MISMATCH

    def test_two_formats_of_one_dataset_are_two_documents_not_an_iteration(self) -> None:
        plan = _plan(
            LISTED,
            _step(
                "step_2",
                "extract_documents_data_tool",
                "step_1",
                document_ids="$steps.step_1.document_ids",
                purpose="every vote of every meeting",
            ),
            *(
                _step(
                    step_id,
                    "generate_document",
                    "step_2",
                    doc_type=doc_type,
                    instructions="every vote",
                    source_dataset="$steps.step_2.dataset",
                )
                for step_id, doc_type in (("step_3", "pdf"), ("step_4", "xlsx"))
            ),
        )

        assert validate_for_each_patterns(plan) == (True, None, None)

    def test_two_questions_asked_after_one_step_are_not_an_iteration(self) -> None:
        plan = _plan(
            LISTED,
            _step("step_2", "search_user_documents_tool", "step_1", query="the budget"),
            _step("step_3", "search_user_documents_tool", "step_1", query="the elections"),
        )

        assert validate_for_each_patterns(plan) == (True, None, None)

    def test_two_facts_of_one_item_are_not_an_iteration(self) -> None:
        contact = _step("step_1", "get_contacts_tool", query="the treasurer")
        plan = _plan(
            contact,
            _step(
                "step_2",
                "search_user_documents_tool",
                "step_1",
                query="$steps.step_1.contacts[0].names[0].displayName",
            ),
            _step(
                "step_3",
                "search_user_documents_tool",
                "step_1",
                query="$steps.step_1.contacts[0].organizations[0].name",
            ),
        )

        assert validate_for_each_patterns(plan) == (True, None, None)

    def test_items_of_two_collections_are_not_an_iteration(self) -> None:
        # No loop walks two lists.
        plan = _plan(
            LISTED,
            *(
                _step(step_id, "read_user_document_tool", "step_1", document_ids=[read])
                for step_id, read in (
                    ("step_2", "$steps.step_1.documents[0].document_id"),
                    ("step_3", "$steps.step_1.document_ids[1]"),
                )
            ),
        )

        assert validate_for_each_patterns(plan) == (True, None, None)

    def test_a_parent_that_declares_no_list_leaves_nothing_to_iterate_over(self) -> None:
        plan = _plan(
            _step("step_1", "read_the_clock_tool"),
            _step("step_2", "search_user_documents_tool", "step_1", query="the budget"),
            _step("step_3", "search_user_documents_tool", "step_1", query="the budget"),
        )

        assert validate_for_each_patterns(plan) == (True, None, None)

    def test_a_parent_nobody_declared_keeps_the_demand(self) -> None:
        # Standing a safety net down takes proof, never ignorance.
        plan = _plan(
            _step("step_1", "some_undeclared_tool"),
            _step("step_2", "search_user_documents_tool", "step_1", query="the budget"),
            _step("step_3", "search_user_documents_tool", "step_1", query="the budget"),
        )

        is_valid, feedback, issue = validate_for_each_patterns(plan)

        assert (is_valid, issue) == (False, SemanticIssueType.CARDINALITY_MISMATCH)
        assert feedback is not None and '"for_each": "$steps.step_1.<collection>"' in feedback


class TestALoopThatCanNeverRun:
    @pytest.mark.parametrize(
        "over",
        [
            pytest.param("$steps.step_9.documents", id="no step of the plan"),
            pytest.param("$steps.step_2.documents", id="the loop itself"),
            pytest.param("documents", id="no reference at all"),
            pytest.param("$steps.step_1", id="a whole step, no collection of it"),
        ],
    )
    def test_it_is_told_what_the_plan_produces(self, over: str) -> None:
        lost = _loop(settings.for_each_max_default).model_copy(update={"for_each": over})

        is_valid, feedback, issue = validate_for_each_patterns(_plan(LISTED, lost), _asking(None))

        assert (is_valid, issue) == (False, SemanticIssueType.FOR_EACH_INVALID_REFERENCE)
        assert feedback is not None
        assert over in feedback, "the planner is told which reference to change"
        assert "$steps.step_1.documents" in feedback

    def test_the_correction_applied_is_accepted(self) -> None:
        plan = _plan(LISTED, _loop(settings.for_each_max_default))

        assert validate_for_each_patterns(plan, _asking(None)) == (True, None, None)


def test_a_loop_may_read_one_fixed_item_beside_its_own() -> None:
    """« Compare each of them with the first »."""
    first_and_each = ["$steps.step_1.documents[0].document_id", "$item.document_id"]
    loop = _loop(settings.for_each_max_default).model_copy(
        update={"parameters": {"document_ids": first_and_each}}
    )

    assert validate_for_each_patterns(_plan(LISTED, loop), _asking(None)) == (True, None, None)
