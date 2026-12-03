"""Runnable source-path oracles, independent of model-generated plans."""

from dataclasses import replace
from typing import Literal

import pytest

from src.domains.agents.registry.catalogue import (
    CostProfile,
    MutationPolicy,
    OutputFieldSchema,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.registry.value_contracts import SemanticFieldRole
from src.domains.agents.services.catalogue.closure import (
    catalogue_source_gaps,
    resolve_closure_additions,
)
from src.domains.agents.services.catalogue.source_paths import construct_source_paths


def contract(
    name: str,
    required: str | None,
    produced: str | None,
    *,
    mutation: Literal["read", "confirm"] = "read",
) -> ToolManifest:
    return ToolManifest(
        name=name,
        agent="contact_agent",
        description="Structural source-path oracle",
        parameters=(
            [ParameterSchema("id", "string", True, "Required handle", semantic_type=required)]
            if required
            else []
        ),
        outputs=(
            [OutputFieldSchema("id", "string", "Produced handle", semantic_type=produced)]
            if produced
            else []
        ),
        cost=CostProfile(),
        permissions=PermissionProfile(),
        mutation_policy=mutation,
        tool_category="readonly" if mutation == "read" else "update",
    )


def cycle() -> tuple[ToolManifest, ToolManifest, ToolManifest]:
    left = contract("left", "event_id", "contact_id")
    right = contract("right", "contact_id", "event_id")
    consumer = contract("consumer", "contact_id", None, mutation="confirm")
    return left, right, consumer


def test_mutual_cycle_never_advertises_a_source_without_a_starting_value() -> None:
    left, right, consumer = cycle()
    result = resolve_closure_additions([consumer], [left, right, consumer])
    assert result.additions == []
    assert result.consumers == {"consumer"}
    assert result.unresolved == {"consumer": {"contact_id"}}
    assert result.blocked_providers == {"left", "right"}


def test_exact_seed_breaks_cycle_and_retains_only_the_needed_runnable_provider() -> None:
    left, right, consumer = cycle()
    result = resolve_closure_additions(
        [consumer],
        [left, right, consumer],
        seeded_parameters={"left": {"id"}},
    )
    assert result.additions == ["left"]
    assert result.unresolved == {}


def test_seed_for_another_parameter_or_tool_never_bootstraps_cycle() -> None:
    left, right, consumer = cycle()
    for seeds in ({"left": {"other_id"}}, {"unavailable": {"id"}}, {"consumer": {"other_id"}}):
        result = resolve_closure_additions(
            [consumer], [left, right, consumer], seeded_parameters=seeds
        )
        assert result.additions == []
        assert result.unresolved == {"consumer": {"contact_id"}}


def test_runnable_alternative_beats_high_scored_provider_with_no_starting_source() -> None:
    left, right, consumer = cycle()
    fallback = contract("fallback", None, "contact_id")
    result = resolve_closure_additions(
        [consumer],
        [left, right, fallback, consumer],
        {"left": 0.99, "fallback": 0.01},
    )
    assert result.additions == ["fallback"]
    assert result.unresolved == {}


def test_every_ancestor_of_a_chain_longer_than_three_hops_is_kept_in_execution_order() -> None:
    types = ["contact_id", "event_id", "message_id", "file_id", "ticket_id"]
    chain = [contract("seed", None, types[0])]
    chain += [
        contract(f"hop_{index}", types[index - 1], type_name)
        for index, type_name in enumerate(types[1:], 1)
    ]
    consumer = contract("consumer", types[-1], None, mutation="confirm")
    result = resolve_closure_additions([consumer], [consumer, *reversed(chain)])
    assert result.additions == ["seed", "hop_1", "hop_2", "hop_3", "hop_4"]
    assert result.unresolved == {}
    assert catalogue_source_gaps([consumer, *chain], chain) == {}
    assert catalogue_source_gaps([consumer, *chain[1:]], chain) == {
        "consumer": {"ticket_id"},
        "hop_1": {"contact_id"},
        "hop_2": {"event_id"},
        "hop_3": {"message_id"},
        "hop_4": {"file_id"},
    }


def test_missing_source_is_explicit_and_mutation_cannot_discover_it() -> None:
    consumer = contract("consumer", "contact_id", None, mutation="confirm")
    mutation = contract("create", None, "contact_id", mutation="confirm")
    result = resolve_closure_additions([consumer], [consumer, mutation])
    assert result.additions == []
    assert result.unresolved == {"consumer": {"contact_id"}}


def test_preseeded_consumer_does_not_request_a_lookup_for_another_entity() -> None:
    _, _, consumer = cycle()
    result = resolve_closure_additions(
        [consumer], [consumer], seeded_parameters={"consumer": {"id"}}
    )
    assert result.additions == []
    assert result.consumers == set()
    assert result.unresolved == {}


def test_declared_location_alternatives_require_one_source_not_every_type() -> None:
    consumer = ToolManifest(
        name="weather",
        agent="weather_agent",
        description="City or address contract",
        parameters=[
            ParameterSchema(
                "location",
                "string",
                True,
                "Location",
                semantic_type="locality",
                semantic_role=SemanticFieldRole("location", accepted_types=("physical_address",)),
            )
        ],
        outputs=[],
        cost=CostProfile(),
        permissions=PermissionProfile(),
    )
    source = contract("contact_address", None, "physical_address")
    result = resolve_closure_additions([consumer], [consumer, source])
    assert result.additions == ["contact_address"]
    assert result.unresolved == {}


def test_generic_roots_and_related_id_types_never_close_an_incompatible_requirement() -> None:
    consumer = contract("consumer", "event_id", None, mutation="confirm")
    sources = [
        contract("text", None, "Text"),
        contract("number", None, "QuantitativeValue"),
        contract("person", None, "contact_id"),
    ]
    result = resolve_closure_additions([consumer], [consumer, *sources])
    assert result.additions == []
    assert result.unresolved == {"consumer": {"event_id"}}


@pytest.mark.parametrize("availability", ["missing", "served", "unserved"])
def test_only_served_mailbox_can_supply_a_message_handle(availability: str) -> None:
    consumer = contract("consumer", "message_id", None, mutation="confirm")
    mailbox = replace(
        contract("get_mail", None, "message_id"),
        unserved_category="email" if availability == "unserved" else None,
    )
    candidates = [consumer] if availability == "missing" else [consumer, mailbox]
    result = resolve_closure_additions([consumer], candidates)
    assert result.additions == (["get_mail"] if availability == "served" else [])
    assert result.unresolved == ({} if availability == "served" else {"consumer": {"message_id"}})


@pytest.mark.parametrize(
    "policy", ["draft", "confirm", "direct", "reversible", "artefact", "sandboxed"]
)
def test_read_category_never_allows_an_act_to_discover_existing_handles(
    policy: MutationPolicy,
) -> None:
    consumer = contract("consumer", "contact_id", None, mutation="confirm")
    source = contract("source", None, "contact_id")
    # from_dict-like malformed or contradictory metadata must not acquire read trust.
    source.mutation_policy = policy
    result = resolve_closure_additions([consumer], [consumer, source])
    assert result.additions == []
    assert result.unresolved == {"consumer": {"contact_id"}}


def test_declared_read_delegation_cannot_discover_a_handle() -> None:
    consumer = contract("consumer", "contact_id", None, mutation="confirm")
    delegated = replace(contract("delegated", None, "contact_id"), delegates_execution=True)
    assert resolve_closure_additions([consumer], [consumer, delegated]).additions == []


def test_only_the_boot_exempt_search_category_may_omit_its_read_policy() -> None:
    consumer = contract("consumer", "contact_id", None, mutation="confirm")
    unknown = replace(contract("source", None, "contact_id"), mutation_policy=None)
    assert resolve_closure_additions([consumer], [consumer, unknown]).additions == []
    search = replace(unknown, name="get_source", tool_category="search")
    assert resolve_closure_additions([consumer], [consumer, search]).additions == ["get_source"]


def test_places_lookup_stays_available_without_fabricating_its_query() -> None:
    from src.domains.agents.places.catalogue_manifests import get_places_catalogue_manifest

    source = get_places_catalogue_manifest
    consumer = contract("consumer", "place_id", None, mutation="confirm")
    index = construct_source_paths([source], {}, {})
    assert source.name not in index.paths
    result = resolve_closure_additions([consumer], [consumer, source])
    assert result.additions == [source.name]
    assert result.unresolved == {"consumer": {"place_id"}}
    assert catalogue_source_gaps([consumer, source], [source]) == {"consumer": {"place_id"}}
    seeded = resolve_closure_additions(
        [consumer], [consumer, source], seeded_parameters={source.name: {"query"}}
    )
    assert seeded.additions == [source.name]
    assert seeded.unresolved == {}


def test_a_required_free_text_criterion_is_not_an_automatic_seed() -> None:
    source = replace(
        contract("lookup", None, "contact_id"),
        parameters=[ParameterSchema("query", "string", True, "Person to find")],
    )
    consumer = contract("consumer", "contact_id", None, mutation="confirm")
    result = resolve_closure_additions([consumer], [consumer, source])
    assert result.additions == [source.name]
    assert result.unresolved == {"consumer": {"contact_id"}}
    assert construct_source_paths([source], {}, {}).paths == {}
    assert construct_source_paths([source], {}, {source.name: {"query"}}).paths == {
        source.name: (source.name,)
    }


def test_planner_sees_places_alternatives_and_context_requirement() -> None:
    from src.domains.agents.places.catalogue_manifests import get_places_catalogue_manifest
    from src.domains.agents.registry.agent_registry import AgentRegistry
    from src.domains.agents.services.smart_catalogue_service import SmartCatalogueService

    published = SmartCatalogueService(AgentRegistry())._manifest_to_dict(
        get_places_catalogue_manifest
    )
    assert published["input_alternatives"] == [
        {"parameters": ["place_ids"]},
        {"parameters": ["place_id"]},
        {"parameters": ["query"]},
        {"parameters": ["location"]},
        {"parameters": ["place_type"], "context": ["position"]},
    ]


@pytest.mark.parametrize("seed", ["open_now", "unrelated", "place_type"])
def test_a_places_filter_or_unresolved_position_does_not_prove_a_source(seed: str) -> None:
    from src.domains.agents.places.catalogue_manifests import get_places_catalogue_manifest

    source = get_places_catalogue_manifest
    assert source.name not in construct_source_paths([source], {}, {source.name: {seed}}).paths


def test_a_seed_never_revives_an_unserved_lookup() -> None:
    from src.domains.agents.places.catalogue_manifests import get_places_catalogue_manifest

    source = replace(get_places_catalogue_manifest, unserved_category="place")
    consumer = contract("consumer", "place_id", None, mutation="confirm")
    result = resolve_closure_additions(
        [consumer], [consumer, source], seeded_parameters={source.name: {"query"}}
    )
    assert result.additions == []
    assert result.unresolved == {"consumer": {"place_id"}}


def test_a_proved_source_beats_a_higher_ranked_conditional_lookup() -> None:
    conditional = replace(
        contract("lookup", None, "contact_id"),
        parameters=[ParameterSchema("query", "string", True, "Person to find")],
    )
    ready = contract("list", None, "contact_id")
    consumer = contract("consumer", "contact_id", None, mutation="confirm")
    result = resolve_closure_additions(
        [consumer], [consumer, conditional, ready], {"lookup": 1.0, "list": 0.0}
    )
    assert result.additions == ["list"]
    assert result.unresolved == {}
