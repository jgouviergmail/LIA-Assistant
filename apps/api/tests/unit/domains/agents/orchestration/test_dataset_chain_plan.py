"""The chain a Pipeline plans for a request about what a SET of documents gives.

Measured on the application's own planner (2026-12-23, twelve plans): identify the
documents, transcribe them into a dataset, build the artefact on the dataset by its
reference::

    step_1 = list_user_documents_tool(subject=…)
    step_2 = extract_documents_data_tool(document_ids=$steps.step_1.document_ids, purpose=…)
    step_3 = generate_interactive_page(instructions=…, source_dataset=$steps.step_2.dataset)

Three things must hold for that plan to run as written: no ``for_each`` is owed (a
transcription handed the whole listing covers each document), every reference is admitted
before execution, and the planner is OFFERED the reference of the dataset for the
artefact's ``source_dataset``, so it never copies records into ``source_data``.
"""

from __future__ import annotations

import pytest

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
from src.domains.agents.interactive_page.catalogue_manifests import (
    generate_interactive_page_catalogue_manifest,
)
from src.domains.agents.orchestration.plan_link_check import unadmitted_links
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType
from src.domains.agents.orchestration.semantic_validator import validate_for_each_patterns
from src.domains.agents.registry import AgentRegistry
from src.domains.agents.semantic.expansion_service import generate_jinja2_suggestions

pytestmark = pytest.mark.unit

#: What the analysis read of « a page with every line of every invoice of my space ».
EVERY_DOCUMENT = {
    "for_each_detected": True,
    "for_each_collection_key": "files",
    "cardinality_magnitude": 999,
}
TOOLS = {
    "step_1": "list_user_documents_tool",
    "step_2": "extract_documents_data_tool",
}


@pytest.fixture(autouse=True)
def _catalogue_loaded(monkeypatch: pytest.MonkeyPatch) -> None:
    """The production declarations, on a registry of this test's own."""
    registry = AgentRegistry()
    for manifest in (
        search_user_documents_catalogue_manifest,
        list_user_documents_catalogue_manifest,
        read_user_document_catalogue_manifest,
        extract_documents_data_catalogue_manifest,
        generate_interactive_page_catalogue_manifest,
        generate_document_catalogue_manifest,
    ):
        registry.register_tool_manifest(manifest)
    monkeypatch.setattr("src.domains.agents.registry.agent_registry._global_registry", registry)


def _step(step_id: str, tool_name: str, **parameters: object) -> ExecutionStep:
    return ExecutionStep(
        step_id=step_id,
        step_type=StepType.TOOL,
        tool_name=tool_name,
        agent_name="test_agent",
        parameters=parameters,
    )


def _plan(*steps: ExecutionStep) -> ExecutionPlan:
    return ExecutionPlan(plan_id="test", user_id="test_user", steps=list(steps))


LISTED = _step("step_1", "list_user_documents_tool", subject="the evaluation sheets")
TRANSCRIBED = _step(
    "step_2",
    "extract_documents_data_tool",
    document_ids="$steps.step_1.document_ids",
    purpose="every score of every sheet",
)


def _artefact(tool_name: str, **parameters: object) -> ExecutionStep:
    return _step("step_3", tool_name, source_dataset="$steps.step_2.dataset", **parameters)


@pytest.mark.parametrize(
    "artefact",
    [
        _artefact("generate_interactive_page", mode="create", instructions="every score"),
        _artefact("generate_document", doc_type="xlsx", instructions="every score"),
    ],
    ids=["page", "document"],
)
def test_the_chain_owes_no_for_each_and_every_reference_is_admitted(
    artefact: ExecutionStep,
) -> None:
    plan = _plan(LISTED, TRANSCRIBED, artefact)

    is_valid, feedback, issue = validate_for_each_patterns(plan, EVERY_DOCUMENT)

    assert (is_valid, issue) == (True, None), feedback
    assert unadmitted_links(plan) == ()


@pytest.mark.parametrize("tool_name", ["generate_interactive_page", "generate_document"])
def test_an_artefact_is_offered_the_reference_of_the_dataset_for_its_data(tool_name: str) -> None:
    offered = generate_jinja2_suggestions(
        tool_name, "source_dataset", ["step_1", "step_2"], step_tool_mapping=TOOLS
    )

    assert offered == ["$steps.step_2.dataset"]


def test_a_transcription_is_offered_the_documents_a_listing_named() -> None:
    offered = generate_jinja2_suggestions(
        "extract_documents_data_tool", "document_ids", ["step_1"], step_tool_mapping=TOOLS
    )

    assert "$steps.step_1.document_ids" in offered


def test_the_chain_as_the_planner_wrote_it_is_built_as_the_chain_that_runs() -> None:
    # Measured 2026-12-24, a real turn, two plans of two: the planner wrapped the array of
    # identifiers in an array, the transcription refused an array inside an array, and the
    # page was never made. The plan is repaired when it is built.
    from unittest.mock import MagicMock

    from src.domains.agents.analysis.query_intelligence import UserGoal
    from src.domains.agents.services.smart_planner_service import SmartPlannerService

    intelligence = MagicMock()
    intelligence.primary_domain = "interactive_page"
    intelligence.domains = ["interactive_page", "document"]
    intelligence.original_query = "a page with every score of every sheet"
    intelligence.english_query = intelligence.original_query
    intelligence.english_enriched_query = intelligence.original_query
    intelligence.user_goal = UserGoal.FIND_INFORMATION
    written = {
        "execution_mode": "sequential",
        "steps": [
            {
                "id": "step_1",
                "tool_name": "list_user_documents_tool",
                "parameters": {"subject": "the evaluation sheets"},
            },
            {
                "id": "step_2",
                "tool_name": "extract_documents_data_tool",
                "parameters": {
                    "document_ids": ["$steps.step_1.document_ids"],
                    "purpose": "every score of every sheet",
                },
                "depends_on": ["step_1"],
            },
            {
                "id": "step_3",
                "tool_name": "generate_interactive_page",
                "parameters": {
                    "mode": "create",
                    "instructions": "every score",
                    "source_dataset": "$steps.step_2.dataset",
                    "filename": None,
                },
                "depends_on": ["step_2"],
            },
        ],
    }
    config = {"configurable": {"user_id": "test_user", "thread_id": "t", "run_id": "r"}}

    plan = SmartPlannerService()._build_plan(written, intelligence, config)

    assert plan.steps[1].parameters["document_ids"] == "$steps.step_1.document_ids"
    assert plan.steps[2].parameters["source_dataset"] == "$steps.step_2.dataset"
    # A null for « no name was asked »: the page's tool takes a string and refuses it.
    assert "filename" not in plan.steps[2].parameters
    assert unadmitted_links(plan) == ()


def test_a_dataset_is_extended_by_its_own_reference() -> None:
    offered = generate_jinja2_suggestions(
        "extract_documents_data_tool", "dataset", ["step_2"], step_tool_mapping=TOOLS
    )

    assert offered == ["$steps.step_2.dataset"]
