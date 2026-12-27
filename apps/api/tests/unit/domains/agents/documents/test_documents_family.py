"""The four doors to the user's documents stay one family, in both engines.

A search answers passages, a listing answers documents, a reader reads them whole, a
transcription turns them into the data an artefact is built on. Two facts hold them
together:

- the ReAct loop keeps every one of them whatever the turn's ranking. A family the router
  did not name keeps ``CATALOGUE_DOMAIN_COVERAGE_TOP_N`` seats (ADR-293): with three loose
  tools the worst-ranked would leave, and measured on real questions (2026-12-23) that was
  the search for a question about another family, or the reader's source for a request
  about a set. The listing and what uses a listing, the reader and the transcription, are
  ONE affordance, on one seat;
- the loop binds a tool's ``@tool`` schema and the planner reads its manifest: both read
  the same words, so a bound one of them states is the bound the other states.
"""

from __future__ import annotations

import re
from itertools import permutations
from types import SimpleNamespace
from typing import Any

import pytest
from langchain_core.tools import BaseTool

from src.core.config import settings
from src.core.constants import CATALOGUE_DOMAIN_COVERAGE_TOP_N, FOR_EACH_PREVIEW_FIELDS
from src.core.context import request_tool_manifests_ctx, user_mcp_tools_ctx
from src.domains.agents.documents.catalogue_manifests import (
    DOCUMENT_AGENT_MANIFEST,
    search_user_documents_catalogue_manifest,
)
from src.domains.agents.documents.dataset_manifest import (
    extract_documents_data_catalogue_manifest,
)
from src.domains.agents.documents.list_manifest import list_user_documents_catalogue_manifest
from src.domains.agents.documents.read_manifest import read_user_document_catalogue_manifest
from src.domains.agents.registry.catalogue import CostProfile, PermissionProfile, ToolManifest
from src.domains.agents.services.react_tool_selector import ReactToolSelector
from src.domains.agents.tools import documents_dataset_tools, documents_tools
from src.infrastructure.mcp.user_context import UserMCPToolsContext

pytestmark = pytest.mark.unit

FAMILY = (
    search_user_documents_catalogue_manifest,
    list_user_documents_catalogue_manifest,
    read_user_document_catalogue_manifest,
    extract_documents_data_catalogue_manifest,
)
#: Another family's tools: enough of them to keep the documents out of the semantic tail.
OTHERS = [f"other_{index}" for index in range(8)]


class _Tool(BaseTool):
    """A native-shaped tool: its instance name IS its manifest name."""

    name: str
    description: str = "a tool"

    def _run(self, *args: Any, **kwargs: Any) -> str:
        return ""


def _bound(ranking: list[str], monkeypatch: pytest.MonkeyPatch) -> set[str]:
    """What the loop binds for a turn about ANOTHER family, under this ranking."""
    monkeypatch.setattr(settings, "react_agent_max_tools", 100)
    monkeypatch.setattr(settings, "react_tool_semantic_top_k", 2)
    manifests = [
        *(
            ToolManifest(
                name=name,
                agent="other_agent",
                description="Another family's tool",
                parameters=[],
                outputs=[],
                cost=CostProfile(),
                permissions=PermissionProfile(hitl_required=False),
            )
            for name in OTHERS
        ),
        *FAMILY,
    ]
    context = UserMCPToolsContext()
    for manifest in manifests:
        context.tool_instances[manifest.name] = _Tool(name=manifest.name)
    context.tool_manifests = manifests
    manifests_token = request_tool_manifests_ctx.set(manifests)
    context_token = user_mcp_tools_ctx.set(context)
    try:
        wrapped, _hitl = ReactToolSelector().select(
            SimpleNamespace(domains=["other"]), ranking=ranking
        )
    finally:
        user_mcp_tools_ctx.reset(context_token)
        request_tool_manifests_ctx.reset(manifests_token)
    return {tool.name for tool in wrapped}


def test_the_agent_names_exactly_its_tools() -> None:
    assert DOCUMENT_AGENT_MANIFEST.tools == [manifest.name for manifest in FAMILY]
    assert {manifest.agent for manifest in FAMILY} == {DOCUMENT_AGENT_MANIFEST.name}


def test_the_family_s_doors_fit_the_seats_a_covered_family_keeps() -> None:
    seats = {manifest.binding_unit or manifest.name for manifest in FAMILY}

    assert len(seats) <= CATALOGUE_DOMAIN_COVERAGE_TOP_N
    # The search stands alone: it answers a precise question with no other door.
    assert search_user_documents_catalogue_manifest.binding_unit is None
    assert (
        list_user_documents_catalogue_manifest.binding_unit
        == read_user_document_catalogue_manifest.binding_unit
        == extract_documents_data_catalogue_manifest.binding_unit
        is not None
    )


def test_every_door_is_bound_whatever_the_turn_s_ranking(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    family = [manifest.name for manifest in FAMILY]

    for order in permutations(family):
        # The documents rank BEHIND every tool of the turn's own family: only the
        # family's coverage can keep them.
        bound = _bound([*OTHERS, *order], monkeypatch)

        assert set(family) <= bound, order


@pytest.mark.parametrize(
    ("tool", "manifest"),
    [
        (documents_tools.search_user_documents_tool, search_user_documents_catalogue_manifest),
        (documents_tools.list_user_documents_tool, list_user_documents_catalogue_manifest),
        (documents_tools.read_user_document_tool, read_user_document_catalogue_manifest),
        (
            documents_dataset_tools.extract_documents_data_tool,
            extract_documents_data_catalogue_manifest,
        ),
    ],
    ids=["search", "list", "read", "extract"],
)
def test_the_loop_and_the_planner_read_the_same_words(tool: Any, manifest: ToolManifest) -> None:
    schema = tool.tool_call_schema.model_json_schema()["properties"]

    assert tool.name == manifest.name
    assert tool.description == manifest.description
    assert {name: field.get("description") for name, field in schema.items()} == {
        parameter.name: parameter.description for parameter in manifest.parameters
    }


def test_the_bound_a_page_publishes_is_the_one_a_whole_read_takes() -> None:
    # A page of a listing is what one whole read takes: the two publish ONE bound, the
    # setting's, in the words the model reads.
    bound = settings.rag_spaces_document_page_max
    by_name = {p.name: p for p in list_user_documents_catalogue_manifest.parameters}
    (document_ids,) = (
        p for p in read_user_document_catalogue_manifest.parameters if p.name == "document_ids"
    )

    assert {c.kind: c.value for c in by_name["limit"].constraints} == {
        "minimum": 1,
        "maximum": bound,
    }
    assert f"1 to {bound}" in by_name["limit"].description
    assert document_ids.schema is not None and document_ids.schema["maxItems"] == bound
    assert f"at most {bound}" in document_ids.description
    # A transcription takes what a listing's page gives, under the same bound.
    (transcribed,) = (
        p for p in extract_documents_data_catalogue_manifest.parameters if p.name == "document_ids"
    )
    assert transcribed.schema is not None and transcribed.schema["maxItems"] == bound
    assert f"at most {bound}" in transcribed.description


def test_a_listing_says_what_to_do_with_the_documents_it_names() -> None:
    # A request about what a SET of documents gives goes listing, then transcription: the
    # listing is where the model learns the second door exists.
    description = list_user_documents_catalogue_manifest.description
    assert read_user_document_catalogue_manifest.name in description
    assert extract_documents_data_catalogue_manifest.name in description


def test_a_door_named_by_another_is_named_with_a_parameter_it_takes() -> None:
    """Told to read a document with « its document_id », a real loop passed a parameter the
    reader does not have: refused, then called again (2026-12-25)."""
    takes = {
        manifest.name: {parameter.name for parameter in manifest.parameters} for manifest in FAMILY
    }
    named = [
        (door, word)
        for manifest in FAMILY
        for door, words in re.findall(r"(\w+_tool) \(([^)]*)\)", manifest.description)
        for word in re.findall(r"\w+_\w+", words)
    ]

    assert named, "no description names a door with what it takes any more"
    assert [(door, word) for door, word in named if word not in takes[door]] == []


def test_a_dataset_says_it_takes_a_document_it_holds_again() -> None:
    # A loop one document of which had given no record made a SECOND dataset of that document
    # alone, then copied its values by hand beside the first (a real turn, 2026-12-25).
    (dataset,) = (
        parameter
        for parameter in extract_documents_data_catalogue_manifest.parameters
        if parameter.name == "dataset"
    )

    assert "A document it already holds is replaced" in dataset.description


def test_what_a_question_shows_of_a_document_is_what_the_listing_publishes() -> None:
    """A loop over the documents a listing found names them in its question: every field
    it shows is one the listing returns, its identifiers named by the list they are in."""
    published = {output.path for output in list_user_documents_catalogue_manifest.outputs}
    shown = {path for path, _ in FOR_EACH_PREVIEW_FIELDS["document"]}

    assert shown and {f"documents[].{path}" for path in shown} <= published
    assert {"document_ids", "documents[].document_id"} <= published
