"""Live read-only tools on an owner call — the agents half (lot 7, lot 8).

Lot 8 (owner decision 2026-09-16): the allowlist is no longer a hand-typed
tuple of three tools but a RULE over the catalogue — every tool that only
reads, in a domain the phone offers, with the parameters a voice can speak —
plus the native lookups the catalogue has no tool for (the person's
memories). The vendor bodies, the completeness guard, the endpoint and the
person's own domain switches all read the same derived list. Provisioning is
idempotent by fingerprint and never blocks a call; execution runs the
registered tool on a synthetic runtime under a bound, and projects the result
the way the ReAct loop does.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Annotated, Any
from uuid import uuid4

import pytest
from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg, tool

import src.domains.agents.telephony.live_tools as mod
from src.core.config import settings
from src.core.mail_reply_state import REPLY_STATE_KEY, ReplyMessage, ReplyState, ReplyStatus
from src.domains.agents.registry.catalogue import ParameterConstraint, ParameterSchema, ToolCategory
from src.domains.agents.services.analysis.domain_availability import FLAG_GATED_DOMAINS
from src.domains.agents.telephony.live_provisioning import ensure_vendor_live_tools
from src.domains.agents.telephony.live_tools import (
    NATIVE_LOOKUPS,
    LiveToolSpec,
    VoiceToolHost,
    assert_live_tools_completeness,
    available_live_tools,
    derive_live_tool_specs,
    exposed_parameter_names,
    live_tool_description,
    live_tool_parameters,
    run_live_tool,
    spec_for,
    tool_descriptions,
    vendor_bodies,
)
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.connectors.models import ConnectorType
from src.domains.shared.phone_domains import PHONE_DOMAINS
from src.domains.telephony.elevenlabs_vendor import ElevenLabsTelephony
from src.domains.telephony.live_tools import LiveToolBinding, live_tool_token
from tests.helpers.telephony_vendors import elevenlabs_vendor_of

#: The real availability function, before any fixture replaces it.
_REAL_AVAILABLE = mod.available_live_tools

# ---------------------------------------------------------------------------
# The rule that derives the allowlist
# ---------------------------------------------------------------------------


@dataclass
class _Manifest:
    name: str
    tool_category: ToolCategory
    mutation_policy: str | None = None
    parameters: list[ParameterSchema] = field(default_factory=list)
    description: str = "Reads something of the person's."
    execution_modes: frozenset[str] = frozenset({"pipeline", "react"})


def _param(name: str, kind: str = "string", **kw: Any) -> ParameterSchema:
    return ParameterSchema(
        name=name,
        type=kind,
        required=kw.get("required", False),
        description=kw.get("d", name),
        semantic_type=kw.get("semantic_type"),
    )


_DOMAINS = {
    "get_emails_tool": "email",
    "send_email_tool": "email",
    "get_events_tool": "event",
    "resolve_reference": "context",
    "platform_logs_tool": "devops",
    "read_document_tool": "file",
    "local_query_engine_tool": "query",
    "get_route_tool": "route",
    "get_route_matrix_tool": "route",
    "get_tasks_tool": "task",
    "list_hue_lights_tool": "hue",
    "search_memories_tool": "memory",
    "list_sms_tool": "sms",
}


def _domain_of(manifest: Any) -> str:
    return _DOMAINS[manifest.name]


def _catalogue() -> list[_Manifest]:
    return [
        _Manifest(
            "get_emails_tool",
            tool_category="search",
            parameters=[
                _param("query"),
                _param("message_id"),
                _param("message_ids", "array"),
                _param("max_results", "integer"),
                _param("detail"),
                _param("page_token"),
                _param("use_cache", "boolean"),
            ],
        ),
        _Manifest("send_email_tool", tool_category="send", mutation_policy="draft"),
        _Manifest(
            "get_events_tool",
            tool_category="search",
            parameters=[_param("query"), _param("event_ids", "array", semantic_type="event_id")],
        ),
        # A context tool is a `system` category with an explicit read policy:
        # it answers only inside a turn, and a call has none.
        _Manifest("resolve_reference", tool_category="system", mutation_policy="read"),
        _Manifest("platform_logs_tool", tool_category="readonly", mutation_policy="read"),
        # Its only required parameter is an id nobody can say on the phone.
        _Manifest(
            "read_document_tool",
            tool_category="readonly",
            mutation_policy="read",
            parameters=[_param("file_id", required=True)],
        ),
        _Manifest(
            "local_query_engine_tool",
            tool_category="readonly",
            mutation_policy="read",
            execution_modes=frozenset({"pipeline"}),
        ),
        _Manifest(
            "get_route_tool",
            tool_category="search",
            parameters=[
                _param("destination", required=True),
                _param("waypoints", "array"),
                _param("avoid_tolls", "boolean"),
            ],
        ),
        _Manifest(
            "get_tasks_tool",
            tool_category="search",
            parameters=[_param("show_completed", "boolean")],
        ),
        # No voice line in the lines file: described by its own words.
        _Manifest(
            "get_route_matrix_tool",
            tool_category="search",
            description="Durations between several origins and destinations.\n\nMore.",
            parameters=[_param("origins", "array", required=True)],
        ),
        # The catalogue reads a spoken adapter answers in their place: mounted, so the
        # adapters exist; never derived beside them.
        _Manifest(
            "search_memories_tool",
            tool_category="search",
            parameters=[_param("query", required=True)],
        ),
        _Manifest("list_sms_tool", tool_category="search"),
    ]


@pytest.mark.unit
def test_the_rule_keeps_every_read_only_tool_of_a_phone_domain_and_nothing_else() -> None:
    """Search tools and explicit ``read`` policies qualify; a tool that acts,
    a `system` tool (it needs a turn), a domain the phone does not offer, a
    pipeline-only tool and a tool whose required parameter is an identifier
    are left out. The native lookups close the list."""
    specs = derive_live_tool_specs(_catalogue(), domain_of=_domain_of)
    names = [s.name for s in specs]
    assert names == [
        "get_emails_tool",
        "get_events_tool",
        "get_route_matrix_tool",
        "get_route_tool",
        "get_tasks_tool",
        *[s.name for s in NATIVE_LOOKUPS],
    ]
    by_name = {s.name: s for s in specs}
    assert by_name["get_emails_tool"].domain == "email"
    # A lookup files under the section named after its domain.
    assert by_name["get_emails_tool"].section == "email"
    assert by_name["get_emails_tool"].parameters == ("query", "max_results", "detail")
    assert by_name["get_route_tool"].parameters == ("destination", "waypoints", "avoid_tolls")
    assert by_name["get_events_tool"].parameters == ("query",)


@pytest.mark.unit
def test_exposed_parameters_hide_identifiers_and_mechanics_but_keep_spoken_arrays() -> None:
    manifest = _Manifest(
        "x",
        tool_category="readonly",
        parameters=[
            _param("query"),
            _param("calendar_id"),
            _param("resource_names", "array"),
            _param("event_ids", "array", semantic_type="event_id"),
            _param("waypoints", "array"),
            _param("page_token"),
            _param("force_refresh", "boolean"),
            _param("payload", "object"),
            _param("min_rating", "number"),
        ],
    )
    assert exposed_parameter_names(manifest) == ("query", "waypoints", "min_rating")


@pytest.mark.unit
def test_native_lookups_recall_the_person_s_memories() -> None:
    """The catalogue has no memory tool (the chat injects memories itself), so
    the phone gets a native lookup reading through the same builder."""
    recall = next(spec for spec in NATIVE_LOOKUPS if spec.name == "recall_memories")
    assert recall.name == "recall_memories" and recall.native is True
    assert recall.domain == "context" and recall.section == "memories"
    params = live_tool_parameters(recall, None)
    assert [(p.name, p.type, p.required) for p in params] == [("query", "string", True)]
    assert recall.name in tool_descriptions()


#: The longest description a voice vendor accepts, on a tool or on one of its parameters:
#: Fish Audio refuses a longer one (422 ``too_long``, measured 2026-12-16) — and with it the
#: whole set, so the conversation. The strictest of the three wires that carry tools:
#: ElevenLabs and Gemini accepted 529 characters the same day.
VOICE_DESCRIPTION_MAX_CHARS = 500


@pytest.mark.unit
def test_every_description_the_voice_sends_fits_the_strictest_vendor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Measured 2026-12-16 on a throwaway Fish Audio agent: one parameter of 529 characters
    (the films' origin) refused the 74 tools whole. Every description a declaration carries,
    the tool's and each nested one, fits the strictest wire."""
    from src.domains.agents.registry.agent_registry import AgentRegistry
    from src.domains.agents.registry.catalogue_loader import initialize_catalogue

    for flag in set(FLAG_GATED_DOMAINS.values()):  # every gate open: the whole catalogue
        monkeypatch.setattr(settings, flag, True)
    registry = AgentRegistry()
    initialize_catalogue(registry)
    monkeypatch.setattr(mod, "get_global_registry", lambda: registry)
    specs = derive_live_tool_specs(
        registry.list_tool_manifests(), domain_of=lambda m: mod.domain_of(m, registry)
    )
    # A guard that reads no gated family guards nothing: the families behind a flag are in.
    assert {"list_cinema_films_tool", "search_news_tool"} <= {s.name for s in specs}
    too_long: list[str] = []

    def walk(node: object, path: str) -> None:
        if isinstance(node, dict):
            text = node.get("description")
            if isinstance(text, str) and len(text) > VOICE_DESCRIPTION_MAX_CHARS:
                too_long.append(f"{path} ({len(text)})")
            for key, value in node.items():
                walk(value, f"{path}.{key}")
        elif isinstance(node, list):
            for index, value in enumerate(node):
                walk(value, f"{path}[{index}]")

    for spec in specs:
        walk(mod.function_declaration(spec), spec.name)
    assert specs and too_long == []


@pytest.mark.unit
def test_the_real_catalogue_yields_the_person_s_services() -> None:
    """Measured against the real manifests: the services the owner named
    (mails, calendar, tasks, reminders, weather, contacts, files, places,
    memories) are there, what acts or administers is not, and every entry
    passes the completeness guard."""
    from src.domains.agents.registry.agent_registry import AgentRegistry
    from src.domains.agents.registry.catalogue_loader import initialize_catalogue

    registry = AgentRegistry()
    initialize_catalogue(registry)
    manifests = registry.list_tool_manifests()
    specs = derive_live_tool_specs(manifests, domain_of=lambda m: mod.domain_of(m, registry))
    names = {s.name for s in specs}
    assert {
        "get_emails_tool",
        "get_events_tool",
        "find_availability_tool",
        "get_tasks_tool",
        "list_reminders_tool",
        "get_current_weather_tool",
        "get_weather_forecast_tool",
        "get_contacts_tool",
        "get_person_overview_tool",
        "get_files_tool",
        "search_user_documents_tool",
        "get_places_tool",
        "get_route_tool",
        "get_open_loops_tool",
        "list_tickets_tool",
        "recall_memories",
    } <= names
    for absent in (
        "send_email_tool",
        "create_event_tool",
        "create_reminder_tool",
        "platform_logs_tool",
        "resolve_reference",
        "get_context_list",
        "delegate_to_sub_agent_tool",
        "read_skill_resource",
        "run_python_tool",
        "local_query_engine_tool",
        "read_document_tool",
        "call_me_tool",
    ):
        assert absent not in names, absent
    served = {s.domain for s in specs}
    assert served <= set(PHONE_DOMAINS)
    # Every domain the voice offers is served by a tool — except the families this
    # environment does not mount, read from the table that says which flag mounts
    # each (the every-gate-open boot test holds the whole list).
    unmounted = {
        domain for domain, flag in FLAG_GATED_DOMAINS.items() if not getattr(settings, flag, False)
    }
    assert set(PHONE_DOMAINS) - served <= unmounted
    # What was SAID is searched by voice; what LIA remembers keeps its spoken door.
    assert "search_conversations_tool" in names and "search_memories_tool" not in names
    assert_live_tools_completeness(manifests, registry=registry)
    assert len(specs) >= 40


@pytest.mark.unit
def test_a_voice_reads_the_categories_of_the_workboard() -> None:
    """The board's categories are read aloud like the rest of it (ADR-276
    amendment 2026-11-11). The rule offers the reader of the categories by
    itself; what it cannot do is describe it for a VOICE — the catalogue's
    words speak of filing a ticket, which no call can do — so it has a line of
    its own. And the board is narrowed to a category by its NAME, which the
    tickets' line must say or the voice model never asks for it."""
    from src.domains.agents.registry.agent_registry import AgentRegistry
    from src.domains.agents.registry.catalogue_loader import initialize_catalogue

    registry = AgentRegistry()
    initialize_catalogue(registry)
    specs = {
        spec.name: spec
        for spec in derive_live_tool_specs(
            registry.list_tool_manifests(), domain_of=lambda m: mod.domain_of(m, registry)
        )
    }
    reader = specs["list_ticket_categories_tool"]
    assert (reader.domain, reader.parameters, reader.native) == ("ticket", (), False)
    lines = tool_descriptions()
    assert "categor" in lines["list_ticket_categories_tool"]
    assert "fil" not in lines["list_ticket_categories_tool"], "a call files nothing"
    assert {"category", "uncategorized"} <= set(specs["list_tickets_tool"].parameters)
    assert "category" in lines["list_tickets_tool"]


@pytest.mark.unit
def test_completeness_refuses_a_native_lookup_without_a_description_line(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        mod, "NATIVE_LOOKUPS", (LiveToolSpec("recall_dreams", "context", "memories", (), True),)
    )
    with pytest.raises(RuntimeError, match="recall_dreams"):
        assert_live_tools_completeness(_catalogue())


@pytest.mark.unit
def test_completeness_refuses_a_section_the_surface_does_not_declare(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        mod, "NATIVE_LOOKUPS", (LiveToolSpec("recall_memories", "context", "nowhere", (), True),)
    )
    with pytest.raises(RuntimeError, match="nowhere"):
        assert_live_tools_completeness(_catalogue())


@pytest.mark.unit
def test_completeness_holds_the_sections_of_every_surface_a_lookup_files_under(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A lookup files under its HOST's surface: ``availability`` is the phone's alone, so a
    lookup filed there would be a section a direct live session never declared."""
    monkeypatch.setattr(
        mod,
        "NATIVE_LOOKUPS",
        (LiveToolSpec("recall_memories", "context", "availability", (), True),),
    )
    with pytest.raises(RuntimeError, match="'availability' is not on the live_session surface"):
        assert_live_tools_completeness(_catalogue())


@pytest.mark.unit
def test_completeness_refuses_a_derived_tool_nobody_can_describe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(mod, "domain_of", lambda m, _r=None: _DOMAINS[m.name])
    blank = [_Manifest("list_hue_lights_tool", tool_category="search", description="   ")]
    with pytest.raises(RuntimeError, match="list_hue_lights_tool"):
        assert_live_tools_completeness(blank)


@pytest.mark.unit
def test_description_prefers_the_voice_line_and_falls_back_to_the_manifest() -> None:
    spoken = LiveToolSpec("get_events_tool", "event", "event", ("query",))
    assert live_tool_description(
        spoken, _Manifest("get_events_tool", tool_category="search", description="x")
    ) == (tool_descriptions()["get_events_tool"])
    long_text = "First paragraph of the catalogue.\n\nSecond paragraph the voice never needs."
    plain = LiveToolSpec("get_route_matrix_tool", "route", "route", ())
    assert live_tool_description(
        plain, _Manifest("get_route_matrix_tool", tool_category="search", description=long_text)
    ) == ("First paragraph of the catalogue.")
    huge = LiveToolSpec("get_route_matrix_tool", "route", "route", ())
    text = live_tool_description(
        huge, _Manifest("get_route_matrix_tool", tool_category="search", description="w" * 1000)
    )
    assert len(text) == mod.LIVE_TOOL_DESCRIPTION_MAX_CHARS


@pytest.mark.unit
def test_live_tool_parameters_carry_the_bounds_the_tool_enforces() -> None:
    """ADR-184: a bound the validator enforces reaches the producer — here in
    the description, since the vendor schema carries no numeric bounds. An
    array travels with the type of its items (measured 2026-09-16: the vendor
    refuses an array whose items carry no description)."""
    manifest = _Manifest(
        name="get_events_tool",
        tool_category="search",
        parameters=[
            _param("query", d="Free text"),
            ParameterSchema(
                name="max_results",
                type="integer",
                required=False,
                description="Max",
                constraints=[
                    ParameterConstraint(kind="minimum", value=1),
                    ParameterConstraint(kind="maximum", value=25),
                ],
            ),
            ParameterSchema(
                name="scope",
                type="string",
                required=True,
                description="Which",
                constraints=[ParameterConstraint(kind="enum", value=["mine", "all"])],
            ),
            _param("waypoints", "array"),
            _param("event_id"),
        ],
    )
    spec = LiveToolSpec(
        "get_events_tool", "event", "event", ("query", "max_results", "scope", "waypoints")
    )
    params = live_tool_parameters(spec, manifest)
    assert [p.name for p in params] == ["query", "max_results", "scope", "waypoints"]
    assert params[1].description == "Max (1 to 25)"
    assert params[2].enum == ("mine", "all") and params[2].required is True
    assert params[3].type == "array" and params[3].items_type == "string"


@pytest.mark.unit
def test_spec_for_knows_only_the_derived_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mod, "_SPECS", derive_live_tool_specs(_catalogue(), domain_of=_domain_of))
    assert spec_for("get_events_tool") is not None
    assert spec_for("recall_memories") is not None
    assert spec_for("send_email_tool") is None
    assert spec_for("") is None


@pytest.mark.unit
async def test_availability_reads_the_flag_the_capabilities_and_the_person_s_switches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    specs = derive_live_tool_specs(_catalogue(), domain_of=_domain_of)
    monkeypatch.setattr(mod, "_SPECS", specs)
    monkeypatch.setattr(settings, "telephony_live_tools_enabled", True)

    async def _hidden(_registry: object) -> set[str]:
        return {"get_tasks_tool"}

    monkeypatch.setattr(mod, "tools_hidden_by_capabilities", _hidden)
    monkeypatch.setattr(mod, "get_global_registry", lambda: object())

    offered = await available_live_tools(disabled_domains=frozenset({"email"}))
    assert [s.name for s in offered] == [
        "get_events_tool",
        "get_route_matrix_tool",
        "get_route_tool",
        "recall_memories",
        "list_sms_tool",
    ]
    # The person switched the memories off too.
    offered = await available_live_tools(disabled_domains=frozenset({"email", "context"}))
    assert "recall_memories" not in [s.name for s in offered]
    monkeypatch.setattr(settings, "telephony_live_tools_enabled", False)
    assert await available_live_tools() == ()


@pytest.mark.unit
async def test_availability_hides_what_no_connector_of_the_account_serves(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RC2.1: a voice is offered the account's tools, never a provider it lacks."""
    specs = derive_live_tool_specs(_catalogue(), domain_of=_domain_of)
    monkeypatch.setattr(mod, "_SPECS", specs)
    monkeypatch.setattr(settings, "telephony_live_tools_enabled", True)

    async def _hidden(_registry: object) -> set[str]:
        return set()

    asked: list[object] = []

    async def _connected_to_nothing_that_serves_it(
        manifests: list[Any], user_id: object
    ) -> list[Any]:
        # The turn's door, asked for this account (its own conditions are proved
        # through the real door in ``test_voice_rule.py``).
        asked.append(user_id)
        return [manifest for manifest in manifests if manifest.name != "get_events_tool"]

    class _Registry:
        def list_tool_manifests(self) -> list[Any]:
            return _catalogue()

    monkeypatch.setattr(mod, "tools_hidden_by_capabilities", _hidden)
    monkeypatch.setattr(mod, "get_global_registry", lambda: _Registry())
    monkeypatch.setattr(mod, "without_person_withdrawals", _connected_to_nothing_that_serves_it)
    person = uuid4()

    offered = await available_live_tools(user_id=person)

    assert "get_events_tool" not in [s.name for s in offered]
    assert asked == [person]
    # Provisioning names nobody: the vendor holds the whole set.
    assert "get_events_tool" in [s.name for s in await available_live_tools()]
    assert asked == [person]


@pytest.mark.unit
async def test_availability_takes_the_caller_s_gate_over_the_telephony_flag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # ADR-300 wave 4: a direct live session is gated by the live capability,
    # not by the telephony flag — it passes its own gate explicitly.
    specs = derive_live_tool_specs(_catalogue(), domain_of=_domain_of)
    monkeypatch.setattr(mod, "_SPECS", specs)

    async def _hidden(_registry: object) -> set[str]:
        return set()

    monkeypatch.setattr(mod, "tools_hidden_by_capabilities", _hidden)
    monkeypatch.setattr(mod, "get_global_registry", lambda: object())
    monkeypatch.setattr(settings, "telephony_live_tools_enabled", False)
    assert await available_live_tools(feature_enabled=True) == specs
    monkeypatch.setattr(settings, "telephony_live_tools_enabled", True)
    assert await available_live_tools(feature_enabled=False) == ()


@pytest.mark.unit
def test_function_declaration_projects_a_derived_tool_and_a_native_lookup(
    _provisioning: dict,
) -> None:
    """One provider-neutral shape (ADR-300 wave 4): the OpenAPI subset every
    live provider's function calling reads, the same projection the vendor
    bodies use without the vendor envelope, and no ``behavior`` — a result
    is awaited."""
    declaration = mod.function_declaration(spec_for("get_route_tool"))  # type: ignore[arg-type]
    assert declaration["name"] == "get_route_tool"
    assert declaration["description"]
    parameters = declaration["parameters"]
    assert parameters["type"] == "object"
    assert parameters["required"] == ["destination"]
    assert parameters["properties"]["destination"]["type"] == "string"
    # The items carry a description: the vendor refuses an array without one
    # (422, measured on the phone and on a live session).
    assert parameters["properties"]["waypoints"] == {
        "type": "array",
        "description": "waypoints",
        "items": {"type": "string", "description": "One value."},
    }
    assert parameters["properties"]["avoid_tolls"]["type"] == "boolean"
    assert "behavior" not in declaration
    native = mod.function_declaration(spec_for("recall_memories"))  # type: ignore[arg-type]
    assert native["name"] == "recall_memories"
    assert native["parameters"]["required"] == ["query"]
    assert native["parameters"]["properties"]["query"]["type"] == "string"
    # The same parameters the vendor bodies carry — plus the vendor's own
    # ``call_id``, which the direct session has no use for: one projection,
    # two envelopes.
    body = vendor_bodies([spec_for("get_route_tool")], token="t", vendor=ElevenLabsTelephony())[0]  # type: ignore[list-item]
    schema = body["tool_config"]["api_schema"]["request_body_schema"]
    assert set(schema["properties"]) - {"call_id"} == set(parameters["properties"])


# ---------------------------------------------------------------------------
# Provisioning, idempotent by fingerprint
# ---------------------------------------------------------------------------


class _Client:
    """The workspace as the vendor keeps it: what it was sent, plus its own defaults
    (measured 2026-11-11), rewritten in place by a PATCH that replaces the config."""

    def __init__(self, fail_create: bool = False, fail_listing: bool = False) -> None:
        self.created: list[dict] = []
        self.deleted: list[str] = []
        self.rewritten: list[tuple[str, dict]] = []
        self.listings = 0
        self.tools: dict[str, dict] = {}
        self.fail_create = fail_create
        self.fail_listing = fail_listing
        self.in_flight = 0
        self.max_in_flight = 0

    async def create_tool(self, body: dict) -> str:
        from src.domains.telephony.client import ElevenLabsAgentsError

        if self.fail_create:
            raise ElevenLabsAgentsError(500, "boom")
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        await asyncio.sleep(0)
        self.in_flight -= 1
        self.created.append(body)
        tool_id = f"tool_{body['tool_config']['name']}"
        if any(tool_id == f"tool_{b['tool_config']['name']}" for b in self.created[:-1]):
            tool_id = f"{tool_id}_{len(self.created)}"  # the vendor never reissues an id
        self.tools[tool_id] = {"disable_interruptions": False, **body["tool_config"]}
        return tool_id

    async def update_tool(self, tool_id: str, body: dict) -> None:
        from src.domains.telephony.client import ElevenLabsAgentsError

        if tool_id not in self.tools:
            raise ElevenLabsAgentsError(404, "gone")
        self.rewritten.append((tool_id, body))
        self.tools[tool_id] = dict(body["tool_config"])

    async def list_tools(self, kind: str) -> list[dict]:
        from src.domains.telephony.client import ElevenLabsAgentsError

        self.listings += 1
        if self.fail_listing:
            raise ElevenLabsAgentsError(500, "boom")
        return [
            {"id": tool_id, "tool_config": config}
            for tool_id, config in self.tools.items()
            if config.get("type") == kind
        ]

    async def delete_tool(self, tool_id: str) -> None:
        self.deleted.append(tool_id)
        self.tools.pop(tool_id, None)


class _DB:
    def __init__(self) -> None:
        self.commits = 0

    async def commit(self) -> None:
        self.commits += 1


def _connector(metadata: dict | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        connector_type=ConnectorType.ELEVENLABS_TELEPHONY,
        connector_metadata=metadata if metadata is not None else {"agent_id": "ag"},
    )


@pytest.fixture
def _provisioning(monkeypatch: pytest.MonkeyPatch) -> dict:
    monkeypatch.setattr(settings, "telephony_live_tools_enabled", True)
    monkeypatch.setattr(settings, "api_url", "https://lia-back.example.test")
    manifests = {m.name: m for m in _catalogue()}
    specs = derive_live_tool_specs(manifests.values(), domain_of=_domain_of)
    monkeypatch.setattr(mod, "_SPECS", specs)
    monkeypatch.setattr(mod, "_manifest_of", lambda name: manifests[name])

    async def _available(**_kw: Any) -> tuple[LiveToolSpec, ...]:
        return specs

    monkeypatch.setattr(mod, "available_live_tools", _available)
    return {"manifests": manifests, "specs": specs}


@pytest.mark.unit
async def test_provisioning_creates_the_tools_once_and_stores_ids_and_fingerprint(
    _provisioning: dict,
) -> None:
    client = _Client()
    db = _DB()
    connector = _connector()
    specs = _provisioning["specs"]

    bindings = await ensure_vendor_live_tools(
        db,
        connector=connector,
        api_key="k",
        api_secret="whsec",
        vendor_of=elevenlabs_vendor_of(lambda _k: client),
    )

    assert [b.name for b in bindings] == [s.name for s in specs]
    assert bindings[0] == LiveToolBinding("get_emails_tool", "tool_get_emails_tool", "email")
    assert len(client.created) == len(specs)
    headers = client.created[0]["tool_config"]["api_schema"]["request_headers"]
    assert headers == {"X-LIA-Tool-Secret": live_tool_token("whsec")}
    assert client.created[0]["tool_config"]["api_schema"]["url"].startswith(
        "https://lia-back.example.test"
    )
    meta = connector.connector_metadata
    assert meta["live_tool_ids"] == {b.name: b.vendor_id for b in bindings}
    assert meta["live_tools_hash"]
    assert meta["agent_id"] == "ag"  # a NEW dict, the old keys kept
    assert db.commits == 1

    # Second call, nothing drifted: the workspace is read and the set held against
    # it (owner decision 2026-11-11), nothing created, rewritten or recorded.
    assert client.listings == 0  # a set just created is exact by construction
    again = await ensure_vendor_live_tools(
        db,
        connector=connector,
        api_key="k",
        api_secret="whsec",
        vendor_of=elevenlabs_vendor_of(lambda _k: client),
    )
    assert again == bindings
    assert len(client.created) == len(specs) and client.rewritten == []
    assert client.listings == 1
    assert db.commits == 1


@pytest.mark.unit
async def test_provisioning_creates_the_tools_concurrently_but_bounded(
    _provisioning: dict,
) -> None:
    """Fifty tools created one after the other would hold the dial for a
    minute: they are created concurrently, under a bound the vendor tolerates."""
    client = _Client()
    await ensure_vendor_live_tools(
        _DB(),
        connector=_connector(),
        api_key="k",
        api_secret="whsec",
        vendor_of=elevenlabs_vendor_of(lambda _k: client),
    )
    assert 1 < client.max_in_flight <= mod.LIVE_TOOL_PROVISIONING_CONCURRENCY


@pytest.mark.unit
async def test_provisioning_replaces_the_tools_when_the_fingerprint_drifts(
    _provisioning: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = _Client()
    connector = _connector(
        {
            "agent_id": "ag",
            "live_tool_ids": {"get_events_tool": "old_a"},
            "live_tools_hash": "stale",
        }
    )
    await ensure_vendor_live_tools(
        _DB(),
        connector=connector,
        api_key="k",
        api_secret="whsec",
        vendor_of=elevenlabs_vendor_of(lambda _k: client),
    )
    assert len(client.created) == len(_provisioning["specs"])
    assert client.deleted == ["old_a"]  # the old ones go, forced by the client


@pytest.mark.unit
async def test_a_vendor_refusal_answers_none_never_a_set_without_tools(_provisioning: dict) -> None:
    """Owner decision 2026-11-11: an owner call never leaves with tools missing. A
    refusal is NONE — the caller refuses the call — never an empty set it would
    read as « no tool to offer » and dial with."""
    client = _Client(fail_create=True)
    connector = _connector()
    bindings = await ensure_vendor_live_tools(
        _DB(),
        connector=connector,
        api_key="k",
        api_secret="whsec",
        vendor_of=elevenlabs_vendor_of(lambda _k: client),
    )
    assert bindings is None
    assert "live_tool_ids" not in connector.connector_metadata


async def _ensure_twice(client: _Client, db: _DB, connector: SimpleNamespace, edit: Any) -> tuple:
    """Provision, let ``edit`` change the workspace as a hand would, provision again."""
    first = await ensure_vendor_live_tools(
        db,
        connector=connector,
        api_key="k",
        api_secret="whsec",
        vendor_of=elevenlabs_vendor_of(lambda _k: client),
    )
    edit(client.tools)
    again = await ensure_vendor_live_tools(
        db,
        connector=connector,
        api_key="k",
        api_secret="whsec",
        vendor_of=elevenlabs_vendor_of(lambda _k: client),
    )
    return first, again


@pytest.mark.unit
async def test_a_tool_edited_on_the_portal_is_rewritten_before_the_owner_call(
    _provisioning: dict,
) -> None:
    client, db, connector = _Client(), _DB(), _connector()

    def _edit(tools: dict) -> None:
        tools["tool_get_events_tool"]["description"] = "Edited by hand on the portal."

    first, again = await _ensure_twice(client, db, connector, _edit)

    assert again == first  # rewritten in place: the same ids, nothing to record
    assert [tool_id for tool_id, _body in client.rewritten] == ["tool_get_events_tool"]
    assert (
        client.tools["tool_get_events_tool"]["description"]
        == tool_descriptions()["get_events_tool"]
    )
    assert db.commits == 1


@pytest.mark.unit
async def test_a_tool_the_workspace_lost_is_re_created_and_recorded_before_the_owner_call(
    _provisioning: dict,
) -> None:
    client, db, connector = _Client(), _DB(), _connector()

    def _lose(tools: dict) -> None:
        del tools["tool_get_events_tool"]

    first, again = await _ensure_twice(client, db, connector, _lose)

    renewed = {binding.name: binding.vendor_id for binding in again}
    assert renewed["get_events_tool"] not in {"tool_get_events_tool"}
    assert renewed["get_events_tool"] in client.tools
    assert connector.connector_metadata["live_tool_ids"] == renewed
    assert {b.name: b.vendor_id for b in first if b.name != "get_events_tool"} == {
        name: tool_id for name, tool_id in renewed.items() if name != "get_events_tool"
    }
    assert db.commits == 2


@pytest.mark.unit
async def test_a_workspace_that_cannot_be_read_answers_none(_provisioning: dict) -> None:
    client, db, connector = _Client(), _DB(), _connector()

    def _blind(_tools: dict) -> None:
        client.fail_listing = True

    _first, again = await _ensure_twice(client, db, connector, _blind)
    assert again is None


@pytest.mark.unit
async def test_provisioning_is_inert_when_the_flag_is_off(
    _provisioning: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mod, "available_live_tools", _REAL_AVAILABLE)
    monkeypatch.setattr(settings, "telephony_live_tools_enabled", False)
    client = _Client()
    bindings = await ensure_vendor_live_tools(
        _DB(),
        connector=_connector(),
        api_key="k",
        api_secret="whsec",
        vendor_of=elevenlabs_vendor_of(lambda _k: client),
    )
    assert bindings == () and client.created == []


@pytest.mark.unit
async def test_provisioning_offers_only_what_the_capabilities_allow(
    _provisioning: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def _only_tasks(**_kw: Any) -> tuple[LiveToolSpec, ...]:
        return tuple(s for s in _provisioning["specs"] if s.name == "get_tasks_tool")

    monkeypatch.setattr(mod, "available_live_tools", _only_tasks)
    client = _Client()
    bindings = await ensure_vendor_live_tools(
        _DB(),
        connector=_connector(),
        api_key="k",
        api_secret="whsec",
        vendor_of=elevenlabs_vendor_of(lambda _k: client),
    )
    assert [b.name for b in bindings] == ["get_tasks_tool"]


@pytest.mark.unit
def test_vendor_bodies_describe_each_tool_and_type_its_arrays(_provisioning: dict) -> None:
    bodies = vendor_bodies(_provisioning["specs"], token="t", vendor=ElevenLabsTelephony())
    by_name = {b["tool_config"]["name"]: b for b in bodies}
    assert (
        by_name["get_events_tool"]["tool_config"]["description"]
        == tool_descriptions()["get_events_tool"]
    )
    # No voice line for the matrix tool: the catalogue's own words serve,
    # first paragraph only.
    assert by_name["get_route_matrix_tool"]["tool_config"]["description"] == (
        "Durations between several origins and destinations."
    )
    assert by_name["get_events_tool"]["tool_config"]["response_timeout_secs"] == (
        settings.telephony_live_tool_timeout_seconds
    )
    waypoints = by_name["get_route_tool"]["tool_config"]["api_schema"]["request_body_schema"][
        "properties"
    ]["waypoints"]
    assert waypoints["type"] == "array" and waypoints["items"]["type"] == "string"
    assert waypoints["items"]["description"]
    # The native lookup is provisioned like any other, on its own route.
    recall = by_name["recall_memories"]["tool_config"]
    assert recall["api_schema"]["url"].endswith("/telephony/tools/recall_memories")
    assert recall["api_schema"]["request_body_schema"]["required"] == ["call_id", "query"]


# ---------------------------------------------------------------------------
# Execution on a synthetic runtime
# ---------------------------------------------------------------------------


def _fake_tool(behaviour: str = "ok"):
    @tool
    async def get_events_tool(
        runtime: Annotated[ToolRuntime, InjectedToolArg],
        query: str = "",
        max_results: int = 10,
    ) -> UnifiedToolOutput:
        """Fake agenda."""
        assert runtime.context is not None and runtime.config["configurable"]["thread_id"]
        # A connector tool reads its clients through the dependency container
        # (measured on Docker dev 2026-09-16: without it get_events_tool answers
        # « Tool dependencies not injected »); the container is bound to a live
        # session for the run.
        assert runtime.context.deps is not None and runtime.context.deps.db is not None
        assert runtime.store is not None
        if behaviour == "raise":
            raise RuntimeError("provider down")
        if behaviour == "slow":
            await asyncio.sleep(5)
        if behaviour == "failure":
            return UnifiedToolOutput.failure(message="No calendar connected", error_code="x")
        return UnifiedToolOutput.data_success(
            message=f"{max_results} events for {query!r}",
            structured_data={
                "count": 40,
                "events": [{"title": "Dentist", "start": "10:00"}]
                + [
                    {"title": f"Meeting number {i} with a long description", "start": "11:00"}
                    for i in range(39)
                ],
            },
        )

    return get_events_tool


@pytest.fixture
def _execution(monkeypatch: pytest.MonkeyPatch) -> dict:
    captured: dict = {"consultations": []}

    async def _store() -> object:
        return object()

    def _record(**kwargs: Any) -> None:
        captured["consultations"].append(kwargs)

    @asynccontextmanager
    async def _recorder(*, run_id: str):  # noqa: ANN202
        captured["collector_run_id"] = run_id
        yield []

    class _Db:
        async def __aenter__(self):  # noqa: ANN204
            captured["session_opened"] = True
            return object()

        async def __aexit__(self, *exc):  # noqa: ANN002, ANN204
            captured["session_closed"] = True
            return False

    class _Deps:
        def __init__(self, db_session):  # noqa: ANN001
            self.db = db_session
            captured["deps"] = self

        async def aclose(self) -> None:
            captured["deps_closed"] = True

    class _Tracker:
        def __init__(self, run_id, user_id, session_id, conversation_id, **kw):  # noqa: ANN001
            captured["tracker"] = {
                "run_id": run_id,
                "user_id": user_id,
                "session_id": session_id,
                "conversation_id": conversation_id,
            }

        async def __aenter__(self):  # noqa: ANN204
            captured["tracker_entered"] = True
            return self

        async def __aexit__(self, *exc):  # noqa: ANN002, ANN204
            captured["tracker_exited"] = True
            return False

    class _Callback:
        def __init__(self, tracker, run_id) -> None:  # noqa: ANN001
            captured["callback"] = (tracker, run_id)
            captured["callback_instance"] = self

    monkeypatch.setattr(mod, "get_tool_context_store", _store)
    monkeypatch.setattr(mod, "record_surface_consultations", _record)
    monkeypatch.setattr(mod, "treatment_recorder", _recorder)
    monkeypatch.setattr(mod, "get_db_context", lambda: _Db())
    monkeypatch.setattr(mod, "ToolDependencies", _Deps)
    monkeypatch.setattr(mod, "TrackingContext", _Tracker)
    monkeypatch.setattr(mod, "TokenTrackingCallback", _Callback)
    monkeypatch.setattr(mod, "_SPECS", derive_live_tool_specs(_catalogue(), domain_of=_domain_of))
    monkeypatch.setattr(settings, "telephony_live_tool_timeout_seconds", 5)
    return captured


async def _run(spec_name: str = "get_events_tool", **args: Any) -> str:
    spec = spec_for(spec_name)
    assert spec is not None
    return await run_live_tool(
        spec,
        args,
        user_id=uuid4(),
        language="fr",
        timezone="Europe/Paris",
        display_name="Alex",
        host=VoiceToolHost.phone_call(uuid4()),
    )


@pytest.mark.unit
async def test_run_validates_args_through_the_tool_schema_and_projects_the_result(
    _execution: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mod, "get_tool", lambda _n: _fake_tool())
    monkeypatch.setattr(settings, "telephony_live_tool_result_max_tokens", 4000)
    text = await _run(query="dentist", max_results="5", invented="x")
    assert text.startswith("5 events for 'dentist'")
    assert "Dentist" in text and "Meeting number 38" in text
    assert "shown" not in text
    # The dependency container and its session live for the run, then close —
    # the clients it cached hold sockets (ADR-283's owner rule).
    assert _execution["session_opened"] and _execution["session_closed"]
    assert _execution["deps_closed"] is True
    # The consultation is filed on the phone_call surface, under the section
    # named after the tool's domain, inside a collector opened for the call
    # (no turn is running).
    (row,) = _execution["consultations"]
    assert row["surface"] == "phone_call"
    assert row["opened"] == ["event"] and row["failed"] == []
    assert _execution["collector_run_id"] == row["run_id"]


def _heavy_tool():
    """Four real-shaped calendar events, each ~1 000 characters raw."""
    raw = {
        "id": "_64p36cpn6h0j6b9g60o30b9k6kq3ab9p6ss32b9n60qj6dho8gs3ee1j8s",
        "summary": "Dentist",
        "start": {"dateTime": "2026-09-20T14:00:00+02:00", "formatted": "dimanche 20 à 14:00"},
        "end": {"dateTime": "2026-09-20T15:00:00+02:00", "formatted": "dimanche 20 à 15:00"},
        "htmlLink": "https://www.google.com/calendar/event?eid=" + "x" * 80,
        "attendees": [
            {"email": f"p{i}@example.com", "responseStatus": "accepted"} for i in range(6)
        ],
        "reminders": {"useDefault": True, "overrides": [{"method": "popup", "minutes": 10}]},
        "iCalUID": "abc@google.com",
        "etag": '"3456"',
        "creator": {"email": "me@example.com"},
        "organizer": {"email": "me@example.com"},
        "description": "Bring the X-ray results. " * 8,
    }

    @tool
    async def get_events_tool(
        runtime: Annotated[ToolRuntime, InjectedToolArg], query: str = ""
    ) -> UnifiedToolOutput:
        """Fake agenda, heavy."""
        return UnifiedToolOutput.data_success(
            message="4 events",
            structured_data={
                "count": 4,
                "events": [dict(raw, summary=f"Event {i}") for i in range(4)],
            },
        )

    return get_events_tool


@pytest.mark.unit
async def test_run_reads_every_item_out_in_words_a_voice_can_say(
    _execution: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Measured on production 2026-09-16: four weekend events, ONE reached the
    voice agent — the raw event JSON ate the budget. Projected for a voice,
    all four fit under the default budget and no identifier or link is read."""
    monkeypatch.setattr(mod, "get_tool", lambda _n: _heavy_tool())
    text = await _run(query="weekend")
    assert all(f"Event {i}" in text for i in range(4))
    assert "shown" not in text
    for forbidden in ("htmlLink", "iCalUID", "etag", "_64p36", "responseStatus", "dateTime"):
        assert forbidden not in text, forbidden
    assert "dimanche 20 à 14:00" in text


def _listed_mail(status: ReplyStatus) -> UnifiedToolOutput:
    """One listed mail carrying where it stands in its conversation (ADR-379)."""
    now = datetime.now(UTC)
    state = ReplyState(
        status=status,
        message=ReplyMessage(
            message_id="m-reply",
            at=now - timedelta(hours=2),
            correspondents="Marc Dupont",
            excerpt="Thursday at ten suits me.",
        ),
        observed_at=now,
        valid_until=now + timedelta(minutes=2),
    )
    return UnifiedToolOutput.data_success(
        message="1 email",
        structured_data={
            "emails": [
                {
                    "id": "m1",
                    "subject": "Thursday?",
                    "from": "Lea Martin <lea@example.org>",
                    REPLY_STATE_KEY: state.model_dump(mode="json"),
                }
            ]
        },
    )


@pytest.mark.unit
@pytest.mark.parametrize(
    ("status", "heard"),
    [
        ("answered", "answered on"),
        ("answer_drafted", "answer drafted, not sent"),
        ("reply_received", "reply received on"),
    ],
)
def test_a_voice_hears_what_happened_to_a_listed_mail(status: ReplyStatus, heard: str) -> None:
    """A voice reads no nested structure, so the state reaches it as its one line
    (ADR-379): told nothing, a call would offer to answer a mail already answered."""
    text = mod._project(_listed_mail(status), "get_emails_tool", {})
    assert heard in text
    assert "Marc Dupont" in text and "Thursday at ten suits me." in text


@pytest.mark.unit
async def test_run_spends_under_the_call_s_own_run_id(
    _execution: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Lot 8: a lookup that spends (an e-mail digest, an embedding search)
    records under ONE run id shared by everything the call costs — the
    tracker is opened around the run, and the runtime config carries its
    callback so the tool's own model calls reach it (ADR-287's lesson: a
    structured door handed no config builds a fresh one nobody tracks)."""
    from src.domains.telephony.spend import phone_call_run_id

    seen: dict[str, Any] = {}

    @tool
    async def get_events_tool(
        runtime: Annotated[ToolRuntime, InjectedToolArg], query: str = ""
    ) -> UnifiedToolOutput:
        """Fake agenda reading its config."""
        seen["callbacks"] = runtime.config.get("callbacks")
        seen["node"] = (runtime.config.get("metadata") or {}).get("langgraph_node")
        return UnifiedToolOutput.data_success(message="ok", structured_data={"events": []})

    monkeypatch.setattr(mod, "get_tool", lambda _n: get_events_tool)
    call_id = uuid4()
    user_id = uuid4()
    await run_live_tool(
        spec_for("get_events_tool"),  # type: ignore[arg-type]
        {"query": "q"},
        user_id=user_id,
        language="fr",
        timezone="Europe/Paris",
        display_name="Alex",
        host=VoiceToolHost.phone_call(call_id),
    )
    tracker = _execution["tracker"]
    assert tracker["run_id"] == phone_call_run_id(call_id)
    assert tracker["user_id"] == user_id
    assert tracker["session_id"] == f"phone_call_{call_id}"
    assert tracker["conversation_id"] is None
    assert _execution["tracker_entered"] and _execution["tracker_exited"]
    callback_tracker, callback_run_id = _execution["callback"]
    assert callback_run_id == phone_call_run_id(call_id)
    assert callback_tracker is _execution.get("tracker_instance", callback_tracker)
    # The callback rides the runtime config (beside the metrics handler the
    # node enrichment adds), so the tool's own model calls reach the tracker.
    assert _execution["callback_instance"] in seen["callbacks"]
    assert seen["node"] == "telephony_live_tool"


@pytest.mark.unit
async def test_run_files_a_live_session_lookup_under_the_session_s_own_run(
    _execution: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-300 wave 4: the same runner, another host — everything a direct
    session looks up is filed on the ``live_session`` surface under the
    session's run id, its spend under its own node."""
    seen: dict[str, Any] = {}

    @tool
    async def get_events_tool(
        runtime: Annotated[ToolRuntime, InjectedToolArg], query: str = ""
    ) -> UnifiedToolOutput:
        """Fake agenda reading its config."""
        seen["node"] = (runtime.config.get("metadata") or {}).get("langgraph_node")
        seen["thread"] = runtime.context.thread_id
        return UnifiedToolOutput.data_success(message="ok", structured_data={"events": []})

    monkeypatch.setattr(mod, "get_tool", lambda _n: get_events_tool)
    session_id = uuid4().hex
    run_id = f"live_session_{session_id}"
    discussion_id = uuid4()
    await run_live_tool(
        spec_for("get_events_tool"),  # type: ignore[arg-type]
        {"query": "q"},
        user_id=uuid4(),
        language="fr",
        timezone="Europe/Paris",
        display_name="Alex",
        host=VoiceToolHost.live_session(session_id, run_id, conversation_id=discussion_id),
    )
    assert _execution["tracker"]["run_id"] == run_id
    assert _execution["tracker"]["session_id"] == f"live_session_{session_id}"
    assert _execution["tracker"]["conversation_id"] == discussion_id
    assert _execution["collector_run_id"] == run_id
    consultation = _execution["consultations"][0]
    assert consultation["surface"] == "live_session"
    assert consultation["run_id"] == run_id
    assert consultation["opened"] == [spec_for("get_events_tool").section]  # type: ignore[union-attr]
    assert seen["node"] == "live_session_tool"
    # The thread is the session's own: context saved by a tool never lands in a conversation.
    assert seen["thread"] == f"live_session:{session_id}"


@pytest.mark.unit
async def test_run_states_the_cut_when_the_result_exceeds_its_budget(
    _execution: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mod, "get_tool", lambda _n: _fake_tool())
    monkeypatch.setattr(settings, "telephony_live_tool_result_max_tokens", 100)
    text = await _run(query="q")
    assert "Dentist" in text  # the first item always passes whole
    assert "Meeting number 38" not in text
    assert "of 40 items are shown" in text


@pytest.mark.unit
async def test_run_reads_a_tool_refusal_as_a_failed_consultation(
    _execution: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mod, "get_tool", lambda _n: _fake_tool("failure"))
    text = await _run()
    assert "No calendar connected" in text
    (row,) = _execution["consultations"]
    assert row["failed"] == ["event"]


@pytest.mark.unit
async def test_run_turns_an_exception_into_a_spoken_line(
    _execution: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mod, "get_tool", lambda _n: _fake_tool("raise"))
    text = await _run()
    assert "provider down" not in text  # never the raw error
    assert text == mod.result_lines()["failed"].format(tool="get_events_tool")


@pytest.mark.unit
async def test_run_bounds_the_lookup_under_the_vendor_timeout(
    _execution: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mod, "get_tool", lambda _n: _fake_tool("slow"))
    monkeypatch.setattr(settings, "telephony_live_tool_timeout_seconds", 5)
    monkeypatch.setattr(mod, "TELEPHONY_LIVE_TOOL_INNER_MARGIN_SECONDS", 4.8)
    text = await _run()
    assert text == mod.result_lines()["timeout"].format(tool="get_events_tool")


@pytest.mark.unit
async def test_run_refuses_a_tool_the_registry_does_not_hold(
    _execution: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mod, "get_tool", lambda _n: None)
    text = await _run()
    assert text == mod.result_lines()["failed"].format(tool="get_events_tool")


@pytest.mark.unit
async def test_run_serves_a_native_lookup_through_its_own_reader(
    _execution: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The memories lookup calls no registry tool: it reads through the
    chat's own profile builder, for the person, ranked on the question."""
    seen: dict[str, Any] = {}

    async def _profile(user_id: str, query: str, **_kw: Any):  # noqa: ANN202
        seen["user_id"], seen["query"] = user_id, query
        return "- likes tea\n\n- dentist on Mondays\n", None, None

    monkeypatch.setattr(mod, "build_psychological_profile", _profile)
    monkeypatch.setattr(
        mod, "get_tool", lambda _n: pytest.fail("no registry tool for a native lookup")
    )
    text = await _run("recall_memories", query="what do I drink")
    assert text == "- likes tea\n- dentist on Mondays"
    assert seen["query"] == "what do I drink" and seen["user_id"]
    (row,) = _execution["consultations"]
    assert row["opened"] == ["memories"] and row["failed"] == []


@pytest.mark.unit
async def test_run_refuses_a_native_lookup_without_its_required_argument(
    _execution: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mod, "build_psychological_profile", lambda *a, **k: pytest.fail("ran"))
    text = await _run("recall_memories")
    assert text == mod.result_lines()["failed"].format(tool="recall_memories")


@pytest.mark.unit
async def test_a_returned_failure_is_told_to_BOTH_authorities(
    _execution: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The register and Prometheus cannot disagree about the same call (ADR-303).

    ``succeeded`` was read and handed to the consultation register, while the
    Prometheus ``outcome`` stayed "ok" because only an exception ever changed
    it. The same function said « failed » to one authority and « ok » to the
    other — and the metric is what an operator watches.
    """
    monkeypatch.setattr(mod, "get_tool", lambda _n: _fake_tool("failure"))
    seen: list[tuple[str, str]] = []

    class _Counter:
        def labels(self, **kwargs: Any):  # noqa: ANN202
            seen.append((kwargs["tool"], kwargs["outcome"]))
            return self

        def inc(self) -> None:
            return None

    monkeypatch.setattr(mod, "telephony_live_tool_calls_total", _Counter())
    await _run()

    # The register was told the section failed…
    assert _execution["consultations"][-1]["failed"] == ["event"]
    # …and so was Prometheus.
    assert seen == [("get_events_tool", "failed")]
