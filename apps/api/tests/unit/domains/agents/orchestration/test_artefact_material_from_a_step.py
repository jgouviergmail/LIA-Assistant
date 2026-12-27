"""What a plan chains into an artefact reaches its writer, through the executor's own door.

« Look for this, then make a page of it » is planned as a read whose result the artefact
takes as its ``source_data``, by reference: ``$steps.step_1.memories``. That value is a LIST,
and the executor validates a native tool's input against its declaration before its body
runs. A parameter declared as text alone refused every such plan before a word was written
(real turn, 2026-12-24: « the request was not accepted by the tool »), while the tool's own
conversion of a structure into text never ran. These tests call no coroutine by hand: they
play the step as the Pipeline does.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest
from langchain_core.utils.function_calling import convert_to_openai_tool

from src.core.context import request_tool_manifests_ctx
from src.domains.agents.document_generation.catalogue_manifests import (
    generate_document_catalogue_manifest,
)
from src.domains.agents.effects import invocation, runtime
from src.domains.agents.interactive_page.catalogue_manifests import (
    generate_interactive_page_catalogue_manifest,
)
from src.domains.agents.orchestration import parallel_executor as pe
from src.domains.agents.orchestration.plan_schemas import ExecutionStep, StepType
from src.domains.agents.registry import AgentRegistry, agent_registry
from src.domains.agents.tools import document_generation_tools as document_tool
from src.domains.agents.tools import interactive_page_tools as page_tool
from src.domains.agents.tools import tool_registry
from src.domains.agents.tools.source_material import source_text
from src.domains.agents.utils.rate_limiting import _rate_limit_tracker
from src.domains.document_generation.dataset_tables import TablesFilled
from src.domains.document_generation.illustrations import IllustrationReport
from src.domains.document_generation.service import GeneratedDocumentResult
from src.domains.interactive_pages.service import ProducedPage
from tests.helpers.runtime_context import installed_runtime_context

pytestmark = pytest.mark.unit

USER = UUID("11111111-1111-1111-1111-111111111111")
FOUND = [
    {"content": "Résultats du club", "score": "16,28"},
    {"content": "Saison suivante", "score": "14,5"},
]
STEPS: dict[str, dict[str, object]] = {"step_1": {"memories": FOUND, "count": 2}}


@pytest.fixture(autouse=True)
def _real_tools(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The two artefact tools as they are declared and registered, on a registry of its own."""
    registry = AgentRegistry()
    manifests = [
        generate_interactive_page_catalogue_manifest,
        generate_document_catalogue_manifest,
    ]
    for manifest in manifests:
        registry.register_tool_manifest(manifest)
    monkeypatch.setattr(agent_registry, "_global_registry", registry)
    monkeypatch.setattr(tool_registry, "_TOOL_REGISTRY", {})
    monkeypatch.setattr(tool_registry, "_INITIALIZED", True)
    monkeypatch.setattr(pe.ToolRegistry, "_instance", None)
    runtime.reset_policy_cache()
    _rate_limit_tracker.clear()
    for tool in (page_tool.generate_interactive_page, document_tool.generate_document):
        tool_registry.register_external_tool(tool)
    # The register of actions is a database's: an artefact claims its line, here at no cost.
    ledger = AsyncMock()
    ledger.claim.return_value = runtime.ClaimTicket(
        effect_id=uuid4(), claim_token=uuid4(), served_result=None
    )
    monkeypatch.setattr(runtime, "_LEDGER", ledger)
    monkeypatch.setattr(invocation, "admit_native_tool", AsyncMock(return_value={}))
    token = request_tool_manifests_ctx.set(manifests)
    yield
    request_tool_manifests_ctx.reset(token)
    runtime.reset_policy_cache()
    _rate_limit_tracker.clear()


@pytest.fixture
def page() -> Iterator[AsyncMock]:
    """The service that writes the page, faked: what it is asked is what the test reads."""
    service = AsyncMock(return_value=ProducedPage(title="Notes", source="<p>x</p>", stored=None))
    with (
        patch.object(page_tool, "is_capability_enabled", AsyncMock(return_value=True)),
        patch.object(page_tool, "produce_page", service),
        patch.object(page_tool, "resolve_page_base", AsyncMock(return_value=None)),
    ):
        yield service


@pytest.fixture
def document() -> Iterator[AsyncMock]:
    """The service that writes the document, faked the same way."""
    service = AsyncMock(
        return_value=GeneratedDocumentResult(
            attachment_id=str(uuid4()),
            filename="a.csv",
            url="/api/v1/attachments/x",
            doc_type="csv",
            size_bytes=10,
            expires_at_iso=None,
            truncated_source=False,
            illustrations=IllustrationReport(),
            tables=TablesFilled(()),
        )
    )
    person = SimpleNamespace(
        id=USER, language="fr", timezone="Europe/Paris", document_illustrations=None
    )
    with (
        patch.object(document_tool, "is_capability_enabled", AsyncMock(return_value=True)),
        patch.object(document_tool, "_load_user", AsyncMock(return_value=person)),
        patch.object(document_tool, "_preferences_of", AsyncMock(return_value=None)),
        patch.object(document_tool, "generate_document_for_user", service),
    ):
        yield service


async def _play(tool_name: str, **parameters: object) -> Any:
    """One step, resolved, validated and run by the executor."""
    step = ExecutionStep(
        step_id="step_2",
        step_type=StepType.TOOL,
        tool_name=tool_name,
        agent_name="test_agent",
        parameters=parameters,
    )
    config = {"configurable": {"thread_id": "t"}, "metadata": {"run_id": "run-test"}}
    with installed_runtime_context(user_id=USER, conversation_id="conversation-1"):
        return await pe._execute_tool_step(step, STEPS, config, 0, None)


CHAINED = {
    "a list by reference": "$steps.step_1.memories",
    "one item by reference": "$steps.step_1.memories[0]",
    "a list by template": "{{ steps.step_1.memories }}",
}


@pytest.mark.parametrize("written", CHAINED.values(), ids=CHAINED.keys())
async def test_a_result_chained_into_a_page_reaches_its_writer(
    page: AsyncMock, written: str
) -> None:
    result = await _play(
        "generate_interactive_page", instructions="une page des notes", source_data=written
    )

    assert result.success is True, result.error
    assert page.await_args is not None
    received = page.await_args.args[0].source_data
    assert isinstance(received, str)
    assert "Résultats du club" in received
    assert "16,28" in received


@pytest.mark.parametrize("written", CHAINED.values(), ids=CHAINED.keys())
async def test_a_result_chained_into_a_document_reaches_its_writer(
    document: AsyncMock, written: str
) -> None:
    result = await _play(
        "generate_document", instructions="les notes", doc_type="csv", source_data=written
    )

    assert result.success is True, result.error
    received = document.await_args.kwargs["source_data"] if document.await_args else None
    assert isinstance(received, str)
    assert "Résultats du club" in received


async def test_a_list_reaches_the_writer_as_the_json_the_tool_says_it_counted(
    page: AsyncMock,
) -> None:
    result = await _play(
        "generate_interactive_page",
        instructions="une page",
        source_data="$steps.step_1.memories",
    )

    assert page.await_args is not None
    received = page.await_args.args[0].source_data
    assert json.loads(received) == FOUND
    assert f"{len(source_text(FOUND))} character(s) of source data" in str(result.result)


@pytest.mark.parametrize(
    "tool",
    [page_tool.generate_interactive_page, document_tool.generate_document],
    ids=["page", "document"],
)
def test_a_model_goes_on_being_asked_for_text(tool: Any) -> None:
    # Some providers refuse a whole request for one parameter whose type they cannot read.
    published = convert_to_openai_tool(tool)["function"]["parameters"]["properties"]

    assert published["source_data"]["type"] == "string"
    assert not {"anyOf", "$ref", "items"} & published["source_data"].keys()


async def test_text_is_left_as_it_was_written_commas_included(page: AsyncMock) -> None:
    result = await _play(
        "generate_interactive_page", instructions="une page", source_data="16,28 ; 14,5"
    )

    assert result.success is True, result.error
    assert page.await_args is not None
    assert page.await_args.args[0].source_data == "16,28 ; 14,5"
