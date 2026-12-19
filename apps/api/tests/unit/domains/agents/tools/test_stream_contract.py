"""Stream identities survive both output modes and never become film identifiers."""

from datetime import UTC, datetime, timedelta

import pytest

from src.domains.agents.context.registry import ContextTypeRegistry
from src.domains.agents.data_registry.models import RegistryItem, RegistryItemType
from src.domains.agents.media import work_identity
from src.domains.agents.media.catalogue_manifests import MEDIA_AGENT_MANIFESTS, MEDIA_TOOL_MANIFESTS
from src.domains.agents.media.stream_payloads import work_item, work_payload
from src.domains.agents.registry.domain_taxonomy import DOMAIN_REGISTRY
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.media.stream_models import Availability, StreamWork, WatchOffer
from src.domains.media.works import WorkRef
from src.infrastructure.startup.errors import StartupCompletenessError

pytestmark = pytest.mark.unit


def test_missing_work_namespace_stops_boot(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        work_identity, "WORK_VOCABULARY", {"movie": work_identity.WORK_VOCABULARY["movie"]}
    )
    with pytest.raises(StartupCompletenessError):
        work_identity.assert_work_vocabulary()


def test_series_has_one_irregular_result_key_and_complete_manifest_chain() -> None:
    domain = DOMAIN_REGISTRY["series"]
    assert domain.result_key == "series"
    assert domain.agent_names == ["series_agent"]
    context = ContextTypeRegistry.get_definition("series")
    assert context.primary_id_field == "tmdb_id"
    assert context.reference_fields == ["title", "original_title", "year"]
    tools = {tool.name: tool for tool in MEDIA_TOOL_MANIFESTS}
    agents = {agent.name: agent for agent in MEDIA_AGENT_MANIFESTS}
    expected = {
        "list_stream_series_tool",
        "search_series_tool",
        "get_series_details_tool",
        "get_series_watchlist_tool",
        "update_series_watchlist_tool",
        "get_series_creators_works_tool",
    }
    assert set(agents["series_agent"].tools) == expected
    assert "list_stream_films_tool" in agents["film_agent"].tools
    for name in expected:
        assert tools[name].context_key == "series"
    write = tools["update_series_watchlist_tool"]
    assert write.mutation_policy == "reversible"
    assert write.parameters[0].semantic_type == "tmdb_series_id"
    film = tools["get_film_details_tool"]
    assert film.parameters[0].semantic_type == "tmdb_film_id"


def test_homonymous_film_and_series_survive_registry_checkpoint() -> None:
    items = []
    for kind in ("movie", "tv"):
        work = StreamWork(ref=WorkRef(kind=kind, tmdb_id=42), title="Same title")
        payload = work_payload(work, country="IT")
        item = work_item(payload, work.ref, "test")
        assert RegistryItem.model_validate_json(item.model_dump_json()) == item
        items.append(item)
    assert [item.id for item in items] == ["film_42", "series_42"]
    assert [item.type for item in items] == [RegistryItemType.FILM, RegistryItemType.SERIES]
    assert items[1].payload["media_url"].endswith("tab=stream&kind=tv&work=42&country=IT")
    output = UnifiedToolOutput.data_success(
        message="Dated source facts.", registry_updates={item.id: item for item in items}
    )
    assert output.success
    assert len(output.registry_updates) == 2


def test_availability_is_dated_not_a_permanent_current_claim() -> None:
    now = datetime.now(UTC)
    ref = WorkRef(kind="tv", tmdb_id=42)
    availability = Availability(
        ref=ref,
        country="FR",
        observed_at=now - timedelta(hours=2),
        expires_at=now - timedelta(hours=1),
        offers=(WatchOffer(provider_id=8, monetization="flatrate", provider_name="Netflix"),),
    )
    payload = work_payload(
        StreamWork(ref=ref, title="Series", availability=availability), country="FR"
    )
    assert payload["availability"]["expires_at"] == availability.expires_at.isoformat().replace(
        "+00:00", "Z"
    )
    assert "available_now" not in payload
    assert payload["availability"]["offers"][0]["monetization"] == "flatrate"
