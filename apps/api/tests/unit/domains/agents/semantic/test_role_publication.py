"""Models must see the exact consumer role the guard enforces (ADR-335, 2026-12-06)."""

from dataclasses import replace

import httpx
import pytest
from langchain_core.runnables import RunnableBinding
from langchain_core.tools import BaseTool, StructuredTool
from langchain_core.utils.function_calling import convert_to_openai_tool
from langchain_openai import ChatOpenAI

from src.core.context import request_tool_manifests_ctx
from src.domains.agents.nodes import react_nodes
from src.domains.agents.registry.agent_registry import AgentRegistry
from src.domains.agents.registry.catalogue import OutputFieldSchema, ParameterSchema
from src.domains.agents.registry.native_call_contracts import native_contract_errors
from src.domains.agents.registry.semantic_callable_inventory import inspect_native_callable
from src.domains.agents.registry.value_contracts import (
    SemanticContractError,
    SemanticFieldRole,
    semantic_role_dict,
    semantic_role_from_value,
)
from src.domains.agents.services import react_tool_selector
from src.domains.agents.services.planner.semantic_contracts import output_contracts
from src.domains.agents.services.react_tool_selector import ReactToolSelector, bound_tool_tokens
from src.domains.agents.services.smart_catalogue_service import SmartCatalogueService
from src.domains.agents.tools.react_tool_wrapper import ReactToolWrapper
from src.domains.agents.tools.weather_tools import get_current_weather_tool
from src.domains.agents.weather.catalogue_manifests import (
    get_current_weather_catalogue_manifest,
)
from src.infrastructure.mcp.tool_adapter import MCPToolAdapter

pytestmark = pytest.mark.unit

# What the weather location accepts from a chained source; the field's own meaning
# comes from the ontology, so no entity or predicate is published on the consumer.
# An empty location means the person's own position: published, so the planner
# reads what the guard applies (ADR-335 amendment 2026-12-06). Every place consumer
# shares the role (``registry/consumer_roles``): an address or a locality.
_ROLE = {
    "role": "location",
    "accepted_types": ["physical_address", "locality"],
    "empty_means": "own_position",
}


def _weather_tool() -> BaseTool:
    instance: object = get_current_weather_tool
    assert isinstance(instance, BaseTool)
    return instance


def test_planner_sees_the_exact_consumer_role_on_real_weather_input() -> None:
    published = SmartCatalogueService(AgentRegistry())._manifest_to_dict(
        get_current_weather_catalogue_manifest
    )
    assert published["parameters"][0]["semantic_role"] == _ROLE


def test_output_contracts_publish_presence_and_never_a_role() -> None:
    """A producer field's meaning is derived from the ontology, never published as a role."""
    outputs = [
        OutputFieldSchema("result.address", "string", "Address", False, "physical_address"),
        OutputFieldSchema("result.city", "string", "City", True, "locality"),
    ]
    assert output_contracts(outputs) == [{"path": "result.city", "nullable": True}]


def test_real_react_selection_publishes_exact_pairs_through_the_sdk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tool = _weather_tool()
    original_schema = inspect_native_callable(tool).public_schema
    monkeypatch.setattr(
        react_tool_selector,
        "get_request_tool_manifests",
        lambda: [get_current_weather_catalogue_manifest],
    )

    def resolve(name: str) -> BaseTool | None:
        return tool if name == tool.name else None

    monkeypatch.setattr(react_tool_selector, "resolve_tool_instance", resolve)
    wrapped, _ = ReactToolSelector().select(None)
    assert len(wrapped) == 1
    wire = convert_to_openai_tool(wrapped[0])
    role = wire["function"]["parameters"]["properties"]["location"]["x-semantic-role"]
    assert role == _ROLE
    assert wrapped[0].args_schema is tool.args_schema
    assert inspect_native_callable(tool).public_schema == original_schema


def test_legacy_wrapper_does_not_invent_a_role() -> None:
    wrapped = ReactToolWrapper(original_tool=_weather_tool())
    wire = convert_to_openai_tool(wrapped)
    assert "x-semantic-role" not in wire["function"]["parameters"]["properties"]["location"]


def test_empty_offered_selection_publishes_no_stale_role(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(react_tool_selector, "get_request_tool_manifests", lambda: [])
    assert ReactToolSelector().select(None)[0] == []


def test_complete_role_round_trip_and_detached_export() -> None:
    role = get_current_weather_catalogue_manifest.parameters[0].semantic_role
    assert role is not None
    exported = semantic_role_dict(role)
    assert semantic_role_from_value(exported) == role
    accepted = exported["accepted_types"]
    assert isinstance(accepted, list)
    accepted.clear()
    assert semantic_role_dict(role) == _ROLE


def test_native_role_projection_does_not_rewrite_an_mcp_wire_schema() -> None:
    schema = {
        "type": "object",
        "properties": {"page-limit": {"type": "integer"}, "model_dump": {"type": "string"}},
        "required": ["page-limit", "model_dump"],
        "additionalProperties": True,
    }
    tool = MCPToolAdapter.from_mcp_tool("test", "search", "Fixture", schema)
    expected = tool.tool_call_schema
    wrapper = ReactToolWrapper(tool)
    assert wrapper.tool_call_schema == expected
    assert wrapper.args_schema is tool.args_schema
    assert "page-limit" in convert_to_openai_tool(wrapper)["function"]["parameters"]["properties"]


@pytest.mark.parametrize("published_role", [False, True])
def test_native_guard_checks_future_nested_role_publication(published_role: bool) -> None:
    role = get_current_weather_catalogue_manifest.parameters[0].semantic_role
    assert role is not None
    annotated = {"type": "string", "x-semantic-role": semantic_role_dict(role)}
    public_leaf = annotated if published_role else {"type": "string"}
    public = {
        "type": "object",
        "properties": {"address": public_leaf},
        "additionalProperties": False,
    }
    declared = {
        "type": "object",
        "properties": {"address": annotated},
        "additionalProperties": False,
    }
    manifest = replace(
        get_current_weather_catalogue_manifest,
        name="get_role_probe_tool",
        parameters=[ParameterSchema("request", "object", True, "Request", schema=declared)],
        outputs=[],
    )

    def body(request: dict[str, str]) -> str:
        return request["address"]

    tool = StructuredTool.from_function(
        func=body,
        name=manifest.name,
        description="Read a fixture",
        args_schema={
            "type": "object",
            "properties": {"request": public},
            "required": ["request"],
        },
    )
    registry = AgentRegistry()
    registry.register_tool_manifest(manifest)
    registry.register_tool_instance(tool.name, tool)
    errors = native_contract_errors(registry, [manifest])
    if published_role:
        assert not errors
    else:
        assert any("role" in error.lower() and "request.address" in error for error in errors)


def test_role_cannot_be_guessed_across_an_alias_or_a_different_callable() -> None:
    manifest = get_current_weather_catalogue_manifest
    aliased = replace(manifest, parameters=[replace(manifest.parameters[0], name="destination")])
    with pytest.raises(SemanticContractError, match="Unpublished native role position"):
        convert_to_openai_tool(ReactToolWrapper(original_tool=_weather_tool(), manifest=aliased))
    with pytest.raises(SemanticContractError, match="exact callable identity"):
        ReactToolWrapper(
            original_tool=_weather_tool(), manifest=replace(manifest, name="another_tool")
        )


def test_conflicting_native_annotation_is_refused_without_changing_the_schema() -> None:
    role = SemanticFieldRole("location", ("locality",))
    native = {
        "type": "object",
        "properties": {"location": {"type": "string", "x-semantic-role": semantic_role_dict(role)}},
    }
    tool = StructuredTool.from_function(
        func=lambda location: location,
        name=get_current_weather_catalogue_manifest.name,
        description="Fixture",
        args_schema=native,
    )
    wrapper = ReactToolWrapper(original_tool=tool, manifest=get_current_weather_catalogue_manifest)
    with pytest.raises(SemanticContractError, match="Conflicting semantic annotation"):
        convert_to_openai_tool(wrapper)
    assert tool.args_schema == native


def test_wrapper_roles_are_owned_by_each_selected_instance() -> None:
    manifest = get_current_weather_catalogue_manifest
    contact_role = SemanticFieldRole("location")
    place_role = SemanticFieldRole("location", ("physical_address",))
    wrappers = [
        ReactToolWrapper(
            original_tool=_weather_tool(),
            manifest=replace(
                manifest, parameters=[replace(manifest.parameters[0], semantic_role=role)]
            ),
        )
        for role in (contact_role, place_role)
    ]
    roles = [
        convert_to_openai_tool(wrapper)["function"]["parameters"]["properties"]["location"][
            "x-semantic-role"
        ]
        for wrapper in wrappers
    ]
    assert roles == [semantic_role_dict(contact_role), semantic_role_dict(place_role)]
    assert roles[0]["accepted_types"] == []
    assert (
        "x-semantic-role"
        not in convert_to_openai_tool(ReactToolWrapper(original_tool=_weather_tool()))["function"][
            "parameters"
        ]["properties"]["location"]
    )


def test_rebuild_uses_the_current_offered_role_and_keeps_injections_private(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tool = _weather_tool()
    monkeypatch.setattr(react_nodes, "resolve_tool_instance", lambda name: tool)
    for offered in ([get_current_weather_catalogue_manifest], []):
        token = request_tool_manifests_ctx.set(offered)
        try:
            rebuilt = react_nodes._rebuild_wrapped_tools([tool.name], {})
            properties = convert_to_openai_tool(rebuilt[0])["function"]["parameters"]["properties"]
            assert ("x-semantic-role" in properties["location"]) is bool(offered)
            assert not {"runtime", "config"} & properties.keys()
            assert rebuilt[0].args_schema is tool.args_schema
        finally:
            request_tool_manifests_ctx.reset(token)


async def test_real_provider_binding_and_token_accounting_include_the_role() -> None:
    def refuse_network(request: httpx.Request) -> httpx.Response:
        raise AssertionError("Schema binding must not make a provider request")

    transport = httpx.MockTransport(refuse_network)
    with httpx.Client(transport=transport) as client:
        async with httpx.AsyncClient(transport=transport) as async_client:
            model = ChatOpenAI(
                model="gpt-4o-mini",
                api_key="synthetic-role-publication-key",
                http_client=client,
                http_async_client=async_client,
            )
            wrapper = ReactToolWrapper(
                original_tool=_weather_tool(), manifest=get_current_weather_catalogue_manifest
            )
            bound = model.bind_tools([wrapper])
            assert isinstance(bound, RunnableBinding)
            tools = bound.kwargs["tools"]
            assert (
                tools[0]["function"]["parameters"]["properties"]["location"]["x-semantic-role"]
                == _ROLE
            )
            actual_tokens = bound_tool_tokens([wrapper])
            assert actual_tokens > bound_tool_tokens(
                [ReactToolWrapper(original_tool=_weather_tool())]
            )
            assert bound_tool_tokens([wrapper]) == actual_tokens
