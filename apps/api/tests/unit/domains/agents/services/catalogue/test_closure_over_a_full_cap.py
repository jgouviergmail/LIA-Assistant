"""A handle's source is offered even when every seat is taken (ADR-183 amendment 2026-12-24).

**The defect, frozen (a real Pipeline turn, 2026-12-24).** « Recap in a page every line this
supplier billed in 2025 » named four domains: page, e-mail, file, document. The
transcription of the documents was the second most relevant tool of the whole turn (0.223),
and it needs the identifiers of the documents. Their only sources, the listing and the
search, sat at 0.003: the search lost its seat to the cap, and the listing the closure
asked for was DROPPED, because each of the ten seats was held by a tool a coverage rule
protects, eight of them scored 0.010 or under. The planner was offered a transcription
nothing could feed, wrote a plan its own validator refused three times, and the person was
asked a question that no answer could settle.

The cap is a filter on relevance. A source has none of its own: it is what makes a relevant
tool usable, so it never competes for a seat. These tests run the REAL registry and the
REAL filtering strategy on the scores of that turn, verbatim.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from src.core.context import request_tool_manifests_ctx
from src.domains.agents.analysis.query_intelligence import QueryIntelligence, UserGoal
from src.domains.agents.registry.agent_registry import AgentRegistry
from src.domains.agents.registry.catalogue_loader import initialize_catalogue
from src.domains.agents.services.smart_catalogue_service import SmartCatalogueService

pytestmark = pytest.mark.unit

LISTING = "list_user_documents_tool"
SEARCH = "search_user_documents_tool"
TRANSCRIPTION = "extract_documents_data_tool"

#: The tools of the turn's four domains its account was offered, each with the router's
#: score, from its ``catalogue_tools_*`` log lines.
MEASURED_SCORES = {
    "generate_interactive_page": 0.677,
    TRANSCRIPTION: 0.223,
    "read_user_document_tool": 0.046,
    "write_spreadsheet_tool": 0.010,
    # Both logged as 0.006; the turn seated the first, so it was the higher of the two.
    "read_document_tool": 0.0064,
    "read_spreadsheet_tool": 0.0057,
    "manage_files_tool": 0.005,
    "append_document_text_tool": 0.003,
    "send_email_to_me_tool": 0.003,
    SEARCH: 0.003,
    LISTING: 0.003,
    "organize_emails_tool": 0.002,
    "share_file_tool": 0.002,
    "get_email_attachment_tool": 0.001,
    "get_files_tool": 0.001,
    "list_mailbox_drafts_tool": 0.001,
    "create_mailbox_draft_tool": 0.001,
    "create_mailbox_reply_draft_tool": 0.001,
    "create_mailbox_forward_draft_tool": 0.001,
    "update_mailbox_draft_tool": 0.001,
    "send_mailbox_draft_tool": 0.001,
    "replace_document_text_tool": 0.001,
    "send_email_tool": 0.001,
    "get_emails_tool": 0.000,
    "delete_mailbox_drafts_tool": 0.000,
    "set_email_read_state_tool": 0.000,
    "manage_mail_folder_tool": 0.000,
    "reply_email_tool": 0.000,
    "forward_email_tool": 0.000,
    "delete_email_tool": 0.000,
    "delete_file_tool": 0.000,
}


@pytest.fixture(scope="module")
def real_registry() -> AgentRegistry:
    """The production catalogue, loaded exactly as the lifespan loads it."""
    registry = AgentRegistry()
    initialize_catalogue(registry)
    return registry


@pytest.fixture
def catalogue(
    real_registry: AgentRegistry, monkeypatch: pytest.MonkeyPatch
) -> Iterator[SmartCatalogueService]:
    """The filtering service, on the real manifests, for this request."""
    monkeypatch.setattr(
        "src.domains.agents.registry.agent_registry._global_registry", real_registry
    )
    token = request_tool_manifests_ctx.set(
        [m for m in real_registry.list_tool_manifests() if m.name in MEASURED_SCORES]
    )
    yield SmartCatalogueService(real_registry)
    request_tool_manifests_ctx.reset(token)


def _the_turn() -> QueryIntelligence:
    """The analysis of the turn, as it was read."""
    return QueryIntelligence(
        original_query="Recap in a page every line this supplier billed in 2025",
        english_query="Recap in a page every line this supplier billed in 2025",
        immediate_intent="create",
        immediate_confidence=0.7,
        user_goal=UserGoal.TAKE_ACTION,
        goal_reasoning="a page is asked",
        domains=["interactive_page", "email", "file", "document"],
        for_each_detected=True,
        for_each_collection_key="interactive_pages",
        is_mutation_intent=False,
    )


def _offered(catalogue: SmartCatalogueService) -> list[str]:
    filtered = catalogue.filter_for_intelligence(
        _the_turn(), tool_selection_result={"all_scores": MEASURED_SCORES}
    )
    return [tool["name"] for tool in filtered.tools]


def test_the_transcription_a_request_calls_for_comes_with_the_source_of_its_documents(
    catalogue: SmartCatalogueService,
) -> None:
    offered = _offered(catalogue)

    assert TRANSCRIPTION in offered, "the case needs the tool the request is about"
    assert {LISTING, SEARCH} & set(offered)


def test_no_document_tool_is_offered_with_an_unknown_source(
    catalogue: SmartCatalogueService,
) -> None:
    filtered = catalogue.filter_for_intelligence(
        _the_turn(), tool_selection_result={"all_scores": MEASURED_SCORES}
    )

    gaps = {
        tool["name"]: tool["semantic_source_gaps"]
        for tool in filtered.tools
        if "semantic_source_gaps" in tool
    }

    assert TRANSCRIPTION not in gaps
    assert "read_user_document_tool" not in gaps
