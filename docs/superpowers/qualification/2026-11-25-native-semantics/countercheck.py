"""Recheck native source admission, nested SMS binding and the rendered Pipeline prompt.

Run with the API interpreter from the repository root, passing an output JSON path.
All records, authorizations, inputs to the router and account-specific decorations are
controlled fixtures. The application builds the catalogue, resolves the references and
renders the prompt. The process refuses network connections and never calls a model.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID

import pytest
import structlog
import tiktoken
from dotenv import load_dotenv
from measure import API, FLAGS, ROOT, offline
from pydantic import ValidationError

if TYPE_CHECKING:
    from src.domains.agents.analysis.query_intelligence import QueryIntelligence
    from src.domains.agents.registry.agent_registry import AgentRegistry
    from src.domains.agents.registry.catalogue import ToolManifest
    from src.domains.agents.services.smart_catalogue_service import FilteredCatalogue
    from src.domains.agents.services.smart_planner_service import SmartPlannerService


async def places(registry: AgentRegistry, manifest: ToolManifest) -> dict[str, object]:
    """Compare the graph verdict with the registered read, mocking only its infrastructure."""
    from langchain_core.utils.function_calling import convert_to_openai_tool
    from langgraph.store.memory import InMemoryStore

    from src.domains.agents.services.catalogue.source_paths import construct_source_paths
    from src.domains.agents.tools.output import UnifiedToolOutput
    from src.domains.connectors.clients.google_places_client import GooglePlacesClient
    from tests.helpers.runtime_context import make_tool_runtime

    tool = registry.get_tool_instance(manifest.name)
    assert tool is not None
    schema = convert_to_openai_tool(tool)["function"]["parameters"]
    roots = construct_source_paths([manifest], {}, {})
    client = AsyncMock(spec=GooglePlacesClient)
    client.search_text.return_value = {
        "places": [
            {
                "id": "place-fixture",
                "displayName": {"text": "Fixture Library"},
                "formattedAddress": "1 Fixture Street",
            }
        ]
    }
    dependencies = MagicMock()
    dependencies.get_connector_service = AsyncMock()
    dependencies.get_connector_service.return_value.is_connector_active = AsyncMock(
        return_value=True
    )
    dependencies.get_or_create_client = AsyncMock(return_value=client)
    runtime = make_tool_runtime(state={}, store=InMemoryStore(), tool_call_id="places_probe")
    with (
        patch("src.domains.agents.tools.base.get_dependencies", return_value=dependencies),
        patch(
            "src.domains.agents.tools.runtime_helpers.get_user_language_safe",
            new=AsyncMock(return_value="en"),
        ),
        patch(
            "src.domains.agents.tools.location_resolution.get_user_home_location",
            new=AsyncMock(return_value=None),
        ),
        patch(
            "src.domains.agents.tools.location_resolution.get_user_last_known_location",
            new=AsyncMock(return_value=None),
        ),
        patch(
            "src.domains.agents.tools.location_resolution.get_browser_geolocation",
            new=AsyncMock(return_value=None),
        ),
    ):
        output = await tool.ainvoke({"runtime": runtime})
        filters_only = await tool.ainvoke({"runtime": runtime, "open_now": True})
        calls_before_query = len(client.mock_calls)
        by_query = await tool.ainvoke({"runtime": runtime, "query": "library"})
    assert isinstance(output, UnifiedToolOutput)
    assert not output.success and output.error_code == "search_criteria_required", (
        output.error_code,
        output.message,
        dependencies.get_or_create_client.await_count,
    )
    assert filters_only.error_code == output.error_code and calls_before_query == 0
    assert roots.paths.get(manifest.name) == (manifest.name,)
    assert by_query.success and len(by_query.registry_updates) == 1, by_query.error_code
    client.search_text.assert_awaited_once()
    assert client.search_text.await_args.kwargs["query"] == "library"
    return {
        "declared_required": [p.name for p in manifest.parameters if p.required],
        "callable_required": schema.get("required", []),
        "graph_path_without_seed": roots.paths[manifest.name],
        "place_id_providers": sorted(roots.providers["place_id"]),
        "business_error_without_criterion": output.error_code,
        "business_error_with_only_open_now": filters_only.error_code,
        "provider_calls_without_criterion": calls_before_query,
        "provider_searches_with_literal_query": client.search_text.await_count,
        "items_returned_by_literal_query": len(by_query.registry_updates),
    }


def sms(registry: AgentRegistry) -> dict[str, object]:
    """Carry an explicitly selected second result through the real formatter and resolver."""
    from src.domains.agents.orchestration.condition_evaluator import (
        ReferenceResolver,
        StepDependencyError,
    )
    from src.domains.agents.semantic.expansion_service import generate_jinja2_suggestions
    from src.domains.agents.sms.projection import project_page
    from src.domains.agents.tools.sms_tools import sms_output
    from src.domains.sms.read_schemas import SmsPage, SmsView

    when = datetime(2026, 11, 25, 12, tzinfo=UTC)
    identifiers = [UUID(int=1), UUID(int=2)]
    rows = [
        SmsView(
            id=key,
            sender="fixture",
            display_name="fixture",
            body="abcd",
            received_at=when,
            date_kind="received",
            origin="fixture",
        )
        for key in identifiers
    ]
    owner = UUID(int=3)
    page = project_page(SmsPage(items=rows, total=2, as_of=when, revision=1), owner=owner)
    source = sms_output(page, "search_sms_tool")
    tool = registry.get_tool_instance("get_sms_tool")
    assert tool is not None and source.success
    args = {"request": {"message_id": "$steps.source.sms_messages[1].id", "body_offset": 2}}
    resolver = ReferenceResolver()
    actual = resolver.resolve_args(args, {"source": source.structured_data})
    selected = tool.tool_call_schema.model_validate(actual).request
    assert (selected.message_id, selected.body_offset) == (identifiers[1], 2)
    with pytest.raises(KeyError):
        resolver.resolve_args(args, {"source": {"sms_messages": []}})
    with pytest.raises(StepDependencyError):
        resolver.resolve_args(
            args, {"source": {"success": False, "error_code": "DEPENDENCY_ERROR"}}
        )
    with pytest.raises(ValidationError):
        tool.tool_call_schema.model_validate({"request": {"message_id": "invalid"}})
    other_identifier = tool.tool_call_schema.model_validate({"request": {"message_id": str(owner)}})
    assert other_identifier.request.message_id == owner and owner not in identifiers
    suggestions = generate_jinja2_suggestions(
        "get_sms_tool",
        "request.message_id",
        ["source"],
        step_tool_mapping={"source": "search_sms_tool"},
    )
    return {
        "native_hints_for_leaf": suggestions,
        "explicit_second_choice_reached_callable_schema": selected.message_id == identifiers[1],
        "preserved_body_offset": selected.body_offset,
        "empty_list": "KeyError",
        "failed_source": "StepDependencyError",
        "malformed_id": "ValidationError",
        "well_formed_owner_uuid_accepted_by_message_schema": True,
    }


async def prompt_pair(
    service: SmartPlannerService,
    intelligence: QueryIntelligence,
    catalogue: FilteredCatalogue,
    offered: list[ToolManifest],
    encoding: tiktoken.Encoding,
    expected_tools: list[str],
) -> dict[str, object]:
    """Change only the declaration pool supplied to the dependency section renderer."""
    from src.domains.agents.semantic.expansion_service import (
        generate_semantic_dependencies_for_prompt,
    )

    selected_names = catalogue.get_tool_names()
    selected = [m for m in offered if m.name in selected_names]
    assert set(selected_names) == {m.name for m in selected}
    domains = intelligence.domains
    with (
        patch(
            "src.domains.agents.services.plan_pattern_learner.get_learned_patterns_prompt",
            new=AsyncMock(return_value=""),
        ),
        patch(
            "src.domains.diagnostics.advisor.get_active_degradations",
            new=AsyncMock(return_value=[]),
        ),
        patch(
            "src.domains.agents.prompts.get_current_datetime_context",
            return_value="2026-11-25T12:00:00+00:00",
        ),
    ):
        wide = await service._build_prompt(
            intelligence, catalogue, {}, is_multi_domain=len(domains) > 1
        )
        scoped = generate_semantic_dependencies_for_prompt(domains, manifests=selected)
        with patch(
            "src.domains.agents.services.smart_planner_service.generate_semantic_dependencies_for_prompt",
            return_value=scoped,
        ) as replacement:
            narrow = await service._build_prompt(
                intelligence, catalogue, {}, is_multi_domain=len(domains) > 1
            )
    if replacement.called:
        assert scoped in narrow
    else:
        assert wide == narrow
    return {
        "selected_by_normal_strategy": selected_names,
        "expected_tools_missing": sorted(set(expected_tools) - set(selected_names)),
        "dependencies_requested": replacement.called,
        "current_rendered_prompt_tokens": len(encoding.encode(wide, disallowed_special=())),
        "scoped_rendered_prompt_tokens": len(encoding.encode(narrow, disallowed_special=())),
    }


async def planner(registry: AgentRegistry, offered: list[ToolManifest]) -> dict[str, object]:
    """Compare normal selection with missing scores and with fixture-favoured scores."""
    from src.core.config import settings
    from src.domains.agents.analysis.query_intelligence import QueryIntelligence, UserGoal
    from src.domains.agents.services.smart_catalogue_service import SmartCatalogueService
    from src.domains.agents.services.smart_planner_service import SmartPlannerService

    catalogue_service = SmartCatalogueService(registry)
    service = SmartPlannerService()
    encoding = tiktoken.get_encoding(settings.token_encoding_name)
    cases = (
        (
            "contact_mail",
            ["contact", "email"],
            "send",
            True,
            "Send an email to the contact identified by the user.",
            ["get_contacts_tool", "send_email_tool"],
        ),
        (
            "event_weather",
            ["event", "weather"],
            "search",
            False,
            "Find tomorrow's weather forecast at the location of tomorrow's event.",
            ["get_events_tool", "get_weather_forecast_tool"],
        ),
        (
            "sms_read",
            ["sms"],
            "search",
            False,
            "Find the SMS the user requested.",
            ["search_sms_tool"],
        ),
    )
    results: dict[str, object] = {}
    for key, domains, intent, mutation, query, expected_tools in cases:
        intelligence = QueryIntelligence(
            original_query=query,
            english_query=query,
            user_goal=UserGoal.TAKE_ACTION if mutation else UserGoal.FIND_INFORMATION,
            immediate_intent=intent,
            immediate_confidence=1.0,
            goal_reasoning="fixture",
            primary_domain=domains[0],
            domains=domains,
            is_mutation_intent=mutation,
        )
        scores = dict.fromkeys(expected_tools, 1.0)
        alternatives = {}
        for profile, selection in (
            ("without_scores", None),
            ("expected_tools_scored", {"all_scores": scores}),
        ):
            catalogue = catalogue_service.filter_for_intelligence(
                intelligence, tool_selection_result=selection
            )
            alternatives[profile] = await prompt_pair(
                service, intelligence, catalogue, offered, encoding, expected_tools
            )
        results[key] = alternatives
    return {"encoding": encoding.name, "cases": results}


async def main() -> dict[str, object]:
    """Install a deterministic catalogue profile and run the three counterchecks."""
    sys.path.insert(0, str(API))
    sys.addaudithook(offline)
    load_dotenv(API / ".env.test", override=True)
    os.environ["OTEL_SDK_DISABLED"] = "true"
    os.environ["TIKTOKEN_CACHE_DIR"] = str(ROOT / ".tmp/tiktoken")
    structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.CRITICAL))
    from src.core.config import settings

    for flag in FLAGS:
        setattr(settings, flag, True)
    from src.core.context import request_tool_manifests_ctx
    from src.domains.agents.registry.agent_registry import AgentRegistry, set_global_registry
    from src.domains.agents.registry.catalogue_loader import initialize_catalogue

    registry = AgentRegistry()
    set_global_registry(registry)
    initialize_catalogue(registry)
    offered = registry.list_tool_manifests()
    token = request_tool_manifests_ctx.set(offered)
    try:
        return {
            "places": await places(
                registry, next(m for m in offered if m.name == "get_places_tool")
            ),
            "sms": sms(registry),
            "planner": await planner(registry, offered),
        }
    finally:
        request_tool_manifests_ctx.reset(token)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    output_path = Path(parser.parse_args().output)
    output_path.write_text(
        json.dumps(asyncio.run(main()), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
