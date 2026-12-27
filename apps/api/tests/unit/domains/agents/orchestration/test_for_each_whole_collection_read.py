"""A read handed a whole collection covers each of its items: no ``for_each`` is owed.

Measured 2026-12-24 on real pipeline turns and on the application's own planner. A request
about every document of a set (« recap every line invoiced by… », « summarise each of the
minutes of my space ») is read ``for_each_detected``, and planned as it should be::

    step_1 = list_user_documents_tool(subject=…)
    step_2 = read_user_document_tool(document_ids=$steps.step_1.document_ids)

The rule then demanded a ``for_each`` over ``$steps.step_1.documents``: three plans refused,
then a clarification, before any call. The demand exists so that no item is dropped — a plan
that reads ``documents[0]`` alone. A read tool handed the WHOLE collection drops none: it
answers for each item in one call.

Narrow on purpose: one act on all is not one act for each. A plan holding any step that is
neither a declared read nor an artefact keeps the demand, and so does a collection handed
whole to anything but a read.
"""

from __future__ import annotations

import pytest

from src.domains.agents.documents.catalogue_manifests import (
    search_user_documents_catalogue_manifest,
)
from src.domains.agents.documents.list_manifest import list_user_documents_catalogue_manifest
from src.domains.agents.documents.read_manifest import read_user_document_catalogue_manifest
from src.domains.agents.emails.catalogue_manifests import send_email_catalogue_manifest
from src.domains.agents.google_contacts.catalogue_manifests import get_contacts_catalogue_manifest
from src.domains.agents.interactive_page.catalogue_manifests import (
    generate_interactive_page_catalogue_manifest,
)
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType
from src.domains.agents.orchestration.semantic_validator import (
    SemanticIssueType,
    validate_for_each_patterns,
)
from src.domains.agents.registry import AgentRegistry

pytestmark = pytest.mark.unit

#: What the analysis read of « summarise each of the minutes of my space ».
EACH_DOCUMENT = {
    "for_each_detected": True,
    "for_each_collection_key": "files",
    "cardinality_magnitude": 999,
}


@pytest.fixture(autouse=True)
def _catalogue_loaded(monkeypatch: pytest.MonkeyPatch) -> None:
    """The production declarations, on a registry of this test's own."""
    registry = AgentRegistry()
    for manifest in (
        search_user_documents_catalogue_manifest,
        list_user_documents_catalogue_manifest,
        read_user_document_catalogue_manifest,
        generate_interactive_page_catalogue_manifest,
        get_contacts_catalogue_manifest,
        send_email_catalogue_manifest,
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


LISTED = _step("step_1", "list_user_documents_tool", subject="the minutes of the board")
READ_ALL = _step("step_2", "read_user_document_tool", document_ids="$steps.step_1.document_ids")


def test_a_read_handed_the_whole_collection_owes_no_for_each() -> None:
    is_valid, feedback, issue = validate_for_each_patterns(_plan(LISTED, READ_ALL), EACH_DOCUMENT)

    assert (is_valid, issue) == (True, None), feedback


def test_an_artefact_built_on_that_read_owes_none_either() -> None:
    page = _step(
        "step_3", "generate_interactive_page", mode="create", source_data="$steps.step_2.content"
    )

    is_valid, feedback, issue = validate_for_each_patterns(
        _plan(LISTED, READ_ALL, page), EACH_DOCUMENT
    )

    assert (is_valid, issue) == (True, None), feedback


def test_reading_the_first_item_alone_is_still_refused_and_told_what_to_iterate() -> None:
    first = _step(
        "step_2",
        "read_user_document_tool",
        document_ids=["$steps.step_1.documents[0].document_id"],
    )

    is_valid, feedback, issue = validate_for_each_patterns(_plan(LISTED, first), EACH_DOCUMENT)

    assert (is_valid, issue) == (False, SemanticIssueType.FOR_EACH_MISSING_CARDINALITY)
    # The correction names a collection the plan really produces, the first it declares.
    assert feedback is not None and '"for_each": "$steps.step_1.documents"' in feedback


def test_a_search_alone_is_still_refused() -> None:
    # A collection produced and handed to nobody: nothing reads each of its items.
    searched = _step("step_1", "search_user_documents_tool", query="the minutes of the board")

    is_valid, _feedback, issue = validate_for_each_patterns(_plan(searched), EACH_DOCUMENT)

    assert (is_valid, issue) == (False, SemanticIssueType.FOR_EACH_MISSING_CARDINALITY)


def test_a_plan_that_acts_keeps_the_demand_even_beside_a_whole_read() -> None:
    # « Send each of them… »: the documents are all read, the act is planned once.
    send = _step("step_3", "send_email_tool", to="someone@example.test", body="…")

    is_valid, _feedback, issue = validate_for_each_patterns(
        _plan(LISTED, READ_ALL, send), EACH_DOCUMENT
    )

    assert (is_valid, issue) == (False, SemanticIssueType.FOR_EACH_MISSING_CARDINALITY)


def test_a_collection_handed_whole_to_an_act_is_no_exemption() -> None:
    contacts = _step("step_1", "get_contacts_tool", query="the board")
    send = _step("step_2", "send_email_tool", to="$steps.step_1.contacts", body="…")

    is_valid, _feedback, issue = validate_for_each_patterns(
        _plan(contacts, send),
        {"for_each_detected": True, "for_each_collection_key": "contacts"},
    )

    assert (is_valid, issue) == (False, SemanticIssueType.FOR_EACH_MISSING_CARDINALITY)


def test_a_collection_handed_whole_to_an_artefact_alone_is_no_exemption() -> None:
    # One page built on a list is not one result for each of its items, and nothing
    # read each of them: the collection must be handed to a READ.
    page = _step(
        "step_2",
        "generate_interactive_page",
        mode="create",
        source_data="$steps.step_1.documents",
    )

    is_valid, _feedback, issue = validate_for_each_patterns(_plan(LISTED, page), EACH_DOCUMENT)

    assert (is_valid, issue) == (False, SemanticIssueType.FOR_EACH_MISSING_CARDINALITY)


def test_a_tool_nobody_declared_keeps_the_demand() -> None:
    # Standing a safety net down takes proof, never ignorance.
    unknown = _step("step_2", "some_undeclared_tool", ids="$steps.step_1.document_ids")

    is_valid, _feedback, issue = validate_for_each_patterns(_plan(LISTED, unknown), EACH_DOCUMENT)

    assert (is_valid, issue) == (False, SemanticIssueType.FOR_EACH_MISSING_CARDINALITY)


def test_a_request_that_asks_for_no_each_is_untouched() -> None:
    first = _step(
        "step_2",
        "read_user_document_tool",
        document_ids=["$steps.step_1.documents[0].document_id"],
    )

    assert validate_for_each_patterns(_plan(LISTED, first), {"for_each_detected": False}) == (
        True,
        None,
        None,
    )
