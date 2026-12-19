"""Stream across real context, history, model projection and capability boundaries."""

import json
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage
from langgraph.store.memory import InMemoryStore

from src.core.config import settings
from src.domains.agents.context.manager import ToolContextManager
from src.domains.agents.context.shown_items import ordinal_list
from src.domains.agents.display.model_history import with_model_view
from src.domains.agents.media import stream_support
from src.domains.agents.media.catalogue_manifests import MEDIA_AGENT_MANIFESTS, MEDIA_TOOL_MANIFESTS
from src.domains.agents.media.stream_payloads import work_item, work_payload
from src.domains.agents.orchestration.tool_data_projection import tool_data_fields
from src.domains.agents.registry import AgentRegistry
from src.domains.agents.services.analysis.query_analysis_schemas import ContextReferenceOutput
from src.domains.agents.services.descriptive_reference import resolve_descriptive_reference
from src.domains.agents.services.turn_catalogue import build_turn_catalogue
from src.domains.agents.telephony import live_tools
from src.domains.agents.tools import series_tools, stream_tools
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.react_tool_wrapper import compose_tool_message
from src.domains.agents.tools.runtime_helpers import validate_runtime_config
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.media.stream_detail_models import WorkDetail
from src.domains.media.stream_models import StreamWork
from src.domains.media.stream_reads import StreamItem, StreamPage, StreamRead
from src.domains.media.works import WorkRef
from src.infrastructure.llm.message_view import MODEL_VIEW_KEY
from tests.helpers.runtime_context import make_tool_runtime

pytestmark = pytest.mark.unit


def _works() -> tuple[StreamWork, ...]:
    return tuple(
        StreamWork(
            ref=WorkRef(kind="tv", tmdb_id=number), title="Twin", original_title=f"Twin {number}"
        )
        for number in (42, 43)
    )


def _page() -> StreamRead:
    now = datetime.now(UTC)
    return StreamRead(
        status="ready",
        server_now=now,
        page=StreamPage(
            generation="test:1",
            country="FR",
            language="fr",
            published_at=now,
            fresh_until=now + timedelta(minutes=30),
            freshness="fresh",
            items=tuple(StreamItem(work=work, platforms=()) for work in _works()),
            offset=0,
            limit=2,
            total=2,
            origin_unread=0,
            failed_sources=("one_source",),
        ),
    )


async def test_opening_one_series_preserves_the_list_for_the_second_reference() -> None:
    store = InMemoryStore()
    runtime = make_tool_runtime(store=store, language="fr")
    with (
        patch.object(stream_support, "person_country", AsyncMock(return_value=("FR", None))),
        patch.object(stream_support, "read_stream", AsyncMock(return_value=_page())),
        patch.object(
            series_tools, "read_work_detail", AsyncMock(return_value=WorkDetail(work=_works()[0]))
        ),
    ):
        result = await stream_tools.list_stream_series_tool.coroutine(runtime=runtime)
        await series_tools.get_series_details_tool.coroutine(tmdb_id=42, runtime=runtime)
    config = validate_runtime_config(runtime, "test")
    assert not isinstance(config, UnifiedToolOutput)
    retained = await ToolContextManager().get_list(
        config.user_id, config.session_id, "series", store
    )
    assert retained is not None
    assert [item["tmdb_id"] for item in retained.items] == [42, 43]
    film = StreamWork(ref=WorkRef(kind="movie", tmdb_id=42), title="Twin")
    film_item = work_item(work_payload(film, country="FR"), film.ref, "test")
    state = json.loads(
        json.dumps(
            {
                "current_turn_id": 3,
                "registry": {
                    **{
                        key: item.model_dump(mode="json")
                        for key, item in result.registry_updates.items()
                    },
                    film_item.id: film_item.model_dump(mode="json"),
                },
                "shown_items": [
                    {"turn_id": 1, "ids": [film_item.id, *result.registry_updates]},
                    {"turn_id": 2, "ids": ["series_42"]},
                ],
            }
        )
    )
    _, listed = ordinal_list(state, "series")
    assert listed[1].item_id == "series_43"
    assert all(item.domain == "series" for item in listed)


def test_homonyms_ask_instead_of_choosing_the_first(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "entity_resolution_enabled", True)
    items = [work_item(work_payload(work, country="FR"), work.ref, "test") for work in _works()]
    state = {
        "current_turn_id": 2,
        "registry": {item.id: item for item in items},
        "shown_items": [{"turn_id": 1, "ids": [item.id for item in items]}],
    }
    reference = ContextReferenceOutput(
        reference_type="descriptive", reference_domain="series", descriptor="Twin"
    )
    with patch(
        "src.domains.agents.services.descriptive_reference.turn_follows_the_conversation",
        return_value=True,
    ):
        resolved = resolve_descriptive_reference(reference, state)
    assert resolved.items == []
    assert {item["tmdb_id"] for item in resolved.candidates} == {42, 43}


def test_both_model_paths_keep_partial_source_failure_and_external_trust() -> None:
    output = stream_support.works_answer(
        _works(),
        kind="tv",
        country="FR",
        tool="list_stream_series_tool",
        facts={"failed_sources": ["one_source"], "catalogue_exhaustive": False},
    )
    manifest = next(item for item in MEDIA_TOOL_MANIFESTS if item.name == "list_stream_series_tool")
    react = compose_tool_message(output, tool_name=manifest.name, budget_tokens=2000)
    assert "external_content" in react and "one_source" in react and "series_43" in react
    pipeline = json.dumps(tool_data_fields(output, manifest=manifest, tool_name=manifest.name))
    assert "one_source" in pipeline and "catalogue_exhaustive" in pipeline
    historical = with_model_view(
        AIMessage(content="<p>Cards</p>"), "Read two series.", output.registry_updates
    )
    view = historical.additional_kwargs[MODEL_VIEW_KEY]["content"]
    assert "external_content" in view and "SERIES" in view
    assert "series_42" in view and '"tv"' in view


async def test_media_off_withholds_every_stream_tool_without_erasing_registry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry = AgentRegistry()
    for manifest in MEDIA_AGENT_MANIFESTS:
        registry.register_agent_manifest(manifest)
    for manifest in MEDIA_TOOL_MANIFESTS:
        registry.register_tool_manifest(manifest)
    with (
        patch(
            "src.domains.feature_switches.registry.disabled_capabilities",
            AsyncMock(return_value=frozenset({PlatformCapability.MEDIA})),
        ),
        patch(
            "src.domains.agents.tools.connector_requirements.unconnected_tool_names",
            return_value=frozenset(),
        ),
    ):
        offered = await build_turn_catalogue(registry, uuid4(), frozenset())
        # The voice follows: its lookups of the section leave with the switch.
        monkeypatch.setattr(live_tools, "get_global_registry", lambda: registry)
        monkeypatch.setattr(
            live_tools,
            "_SPECS",
            live_tools.derive_live_tool_specs(
                registry.list_tool_manifests(),
                domain_of=lambda manifest: live_tools.domain_of(manifest, registry),
            ),
        )
        spoken = await live_tools.available_live_tools(feature_enabled=True)
    assert offered == []
    assert all(registry.get_tool_manifest(item.name) == item for item in MEDIA_TOOL_MANIFESTS)
    assert {spec.domain for spec in live_tools.live_tool_specs()} == {
        "broadcast",
        "film",
        "series",
    }
    assert spoken == ()


@pytest.mark.parametrize(
    "name,args",
    [
        ("list_stream_films_tool", {}),
        ("list_stream_series_tool", {}),
        ("search_series_tool", {"query": "Twin"}),
        ("get_series_details_tool", {"tmdb_id": 42}),
        ("get_series_watchlist_tool", {}),
        ("update_series_watchlist_tool", {"tmdb_id": 42, "keep": True}),
    ],
)
async def test_bound_wrapper_outside_graph_is_typed_refusal(
    name: str, args: dict[str, object]
) -> None:
    module = stream_tools if name.startswith("list_stream") else series_tools
    output = await getattr(module, name).ainvoke(args)
    assert isinstance(output, UnifiedToolOutput)
    assert not output.success and output.error_code
