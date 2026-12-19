"""What a voice can fill, and what a lookup runs on (ADR-290 amendment 2026-12-15).

Three limits the rule hid until a domain newer than itself met them, each measured before it
was written:

- a series title search refused every voice lookup — it asks its run for an identity the
  voice's runtime did not carry;
- an article's reference passed for a word a person can say, so the article reader would
  have been offered alone, with nothing to hand it;
- a read whose only parameter is a request OBJECT was left out in silence, whatever fields a
  voice could have filled.

And one asymmetry measured on the catalogue the same day: the voice offered a person the
inbox analysis they had left off and the SMS they had not consented to, which their turn
withholds — the person's own conditions now have one door, shared by both.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest

import src.domains.agents.telephony.live_tools as mod
from src.core.run_config import run_id_of
from src.domains.agents.dependencies import ToolDependencies
from src.domains.agents.emails import inbox_analysis_availability
from src.domains.agents.emails.get_emails_manifest import get_emails_catalogue_manifest
from src.domains.agents.emails.inbox_analysis_manifest import (
    get_inbox_analysis_catalogue_manifest,
)
from src.domains.agents.memory.catalogue_manifests import (
    search_conversations_catalogue_manifest,
    search_memories_catalogue_manifest,
)
from src.domains.agents.news.catalogue_manifests import NEWS_TOOL_MANIFESTS
from src.domains.agents.news.query_schema import NewsToolQuery
from src.domains.agents.registry.agent_registry import AgentRegistry
from src.domains.agents.registry.catalogue import ParameterConstraint, ParameterSchema
from src.domains.agents.sms import availability as sms_availability
from src.domains.agents.sms.catalogue_manifests import SMS_TOOL_MANIFESTS
from src.domains.agents.telephony.live_tools import (
    VoiceToolHost,
    derive_live_tool_specs,
    exposed_parameter_names,
    live_tool_parameters,
)
from src.domains.agents.telephony.voice_parameters import projected_parameter
from src.domains.agents.tools.news_tools import search_news_tool
from src.infrastructure.owner_identity import OwnerIdentity

pytestmark = pytest.mark.unit

_NEWS = {str(manifest.name): manifest for manifest in NEWS_TOOL_MANIFESTS}
_SMS = {str(manifest.name): manifest for manifest in SMS_TOOL_MANIFESTS}


def _derived(*manifests: Any, domain: str = "email") -> dict[str, Any]:
    """What the rule derives from these manifests alone, the natives left aside."""
    specs = derive_live_tool_specs(manifests, domain_of=lambda _m: domain)
    return {spec.name: spec for spec in specs if not spec.native}


class _Manifest:
    """The few manifest attributes the rule reads."""

    def __init__(self, name: str, parameters: list[ParameterSchema]) -> None:
        self.name = name
        self.tool_category = "search"
        self.mutation_policy = None
        self.parameters = parameters
        self.description = "Reads something of the person's."
        self.execution_modes = frozenset({"pipeline", "react"})


def _param(name: str, kind: str = "string", **extra: Any) -> ParameterSchema:
    return ParameterSchema(
        name=name,
        type=kind,
        required=extra.pop("required", False),
        description=extra.pop("description", name),
        **extra,
    )


# ---------------------------------------------------------------------------
# An identifier is what the ontology says nobody can utter
# ---------------------------------------------------------------------------


def test_a_resource_handle_of_the_ontology_is_never_a_spoken_parameter() -> None:
    """``reference`` matches no identifier spelling: its semantic type is what names it."""
    reader = _Manifest(
        "read_thing_tool",
        [
            _param("reference", required=True, semantic_type="news_article_reference"),
            _param("offset", "integer"),
        ],
    )
    assert exposed_parameter_names(reader) == ("offset",)
    assert "read_thing_tool" not in _derived(reader)


def test_the_article_reader_is_not_offered_without_a_reference_to_hand_it() -> None:
    assert "get_news_article_tool" not in _derived(_NEWS["get_news_article_tool"])


# ---------------------------------------------------------------------------
# A request object is offered as the fields a voice can fill
# ---------------------------------------------------------------------------


def test_a_request_object_is_offered_as_its_speakable_fields() -> None:
    spec = _derived(_NEWS["search_news_tool"])["search_news_tool"]
    assert spec.nested_under == "request"
    # What a voice can say of an article search; never an identifier list or a page cursor.
    assert {"search", "since", "until", "read", "topics_only", "limit"} <= set(spec.parameters)
    assert not {"source_ids", "topic_ids", "cursor"} & set(spec.parameters)

    projected = {p.name: p for p in live_tool_parameters(spec, _NEWS["search_news_tool"])}
    assert projected["search"].type == "string" and projected["search"].required is False
    assert projected["read"].enum == ("all", "read", "unread")
    assert projected["topics_only"].type == "boolean"
    assert projected["limit"].type == "integer"
    assert all(parameter.description.strip() for parameter in projected.values())


def test_a_request_object_whose_required_field_cannot_be_spoken_is_left_out() -> None:
    """One SMS is read by its id: flattening must not offer a call no voice can complete."""
    assert "get_sms_tool" not in _derived(_SMS["get_sms_tool"], domain="sms")


def _request_tool(properties: dict[str, Any], required: list[str]) -> _Manifest:
    schema = {"type": "object", "properties": properties, "required": required}
    return _Manifest("ask_tool", [_param("request", "object", required=True, schema=schema)])


def test_a_request_field_the_ontology_files_as_a_handle_is_never_spoken() -> None:
    """The request's fields are read like the tool's own: a handle by its semantic type."""
    handle = {"type": "string", "x-semantic-type": "news_article_reference"}
    words = {"type": "string", "description": "Words to look for."}
    optional = _request_tool({"reference": handle, "about": words}, required=[])
    assert _derived(optional)["ask_tool"].parameters == ("about",)
    # Required, nobody can hand it over: the tool has no voice shape.
    assert "ask_tool" not in _derived(_request_tool({"reference": handle}, required=["reference"]))


def test_a_request_field_publishes_the_bounds_its_tool_enforces() -> None:
    """ADR-184: what the tool's own schema would refuse, the voice model can read."""
    tool = _request_tool(
        {
            "about": {"anyOf": [{"type": "string", "maxLength": 80}, {"type": "null"}]},
            "since": {"type": "string", "format": "date-time", "description": "From when."},
            "count": {"type": "integer", "minimum": 1, "maximum": 5, "description": "How many."},
        },
        required=["about"],
    )
    spec = _derived(tool)["ask_tool"]
    projected = {parameter.name: parameter for parameter in live_tool_parameters(spec, tool)}
    assert projected["about"].required is True
    assert projected["about"].description == "about (at most 80 characters)"
    assert projected["since"].description == "From when. (ISO 8601 with its offset)"
    assert projected["count"].description == "How many. (1 to 5)"


def test_a_one_sided_bound_is_published_on_both_paths() -> None:
    """ADR-184, measured 2026-12-15 on the whole voice catalogue: two exposed parameters
    carry a minimum and no maximum (a currency amount, a mail's part) — the tool refuses
    below it, so the voice model reads it, whether it is the tool's own or a request field."""
    tool = _request_tool(
        {
            "page": {"type": "integer", "minimum": 1, "description": "Which page."},
            "limit": {"type": "integer", "maximum": 9, "description": "How many."},
        },
        required=[],
    )
    projected = {p.name: p for p in live_tool_parameters(_derived(tool)["ask_tool"], tool)}
    assert projected["page"].description == "Which page. (at least 1)"
    assert projected["limit"].description == "How many. (at most 9)"
    own = projected_parameter(
        ParameterSchema(
            name="amount",
            type="number",
            required=True,
            description="How much.",
            constraints=[ParameterConstraint(kind="minimum", value=0)],
        )
    )
    assert own.description == "How much. (at least 0)"


def test_a_request_object_beside_other_parameters_is_left_out() -> None:
    """Only the single-request shape is flattened: two namespaces in one call would collide."""
    mixed = _Manifest(
        "mixed_tool",
        [
            _param(
                "request",
                "object",
                required=True,
                schema={"type": "object", "properties": {"query": {"type": "string"}}},
            ),
            _param("query"),
        ],
    )
    assert "mixed_tool" not in _derived(mixed)


def test_a_flattened_lookup_reaches_its_tool_as_the_request_object() -> None:
    spec = _derived(_NEWS["search_news_tool"])["search_news_tool"]
    validated = mod._validated_args(
        search_news_tool, {"search": "énergie", "read": "unread", "invented": "x"}, spec
    )
    assert validated == {"request": NewsToolQuery(search="énergie", read="unread")}
    # A value the tool's own schema refuses is refused here too, never passed on.
    assert mod._validated_args(search_news_tool, {"read": "sometimes"}, spec) is None


# ---------------------------------------------------------------------------
# A native lookup stands for the catalogue tools it answers in their place
# ---------------------------------------------------------------------------


def test_a_catalogue_tool_a_native_lookup_stands_for_is_not_offered_twice() -> None:
    """The SMS adapter keeps its consent guard and its voice budget: the two reads the rule
    could now flatten by itself stay its own, under the one name the vendor already holds."""
    specs = derive_live_tool_specs(SMS_TOOL_MANIFESTS, domain_of=lambda _m: "sms")
    assert [spec.name for spec in specs if not spec.native] == []
    (adapter,) = [spec for spec in specs if spec.name == "list_sms_tool"]
    assert adapter.native is True
    assert set(adapter.stands_for) == {"list_sms_tool", "search_sms_tool"}


def test_a_native_lookup_exists_while_a_tool_it_stands_for_is_mounted() -> None:
    """A deployment's flags decide what the catalogue mounts: an adapter whose every
    catalogue tool is unmounted has nothing to stand for, and its domain is not served."""
    assert derive_live_tool_specs([], domain_of=lambda _m: "sms") == ()
    sms = derive_live_tool_specs([_SMS["search_sms_tool"]], domain_of=lambda _m: "sms")
    assert [spec.name for spec in sms] == ["list_sms_tool"]
    # The memories keep their spoken door: the catalogue's own search is not offered beside.
    memory = derive_live_tool_specs(
        [search_memories_catalogue_manifest], domain_of=lambda _m: "memory"
    )
    assert [spec.name for spec in memory] == ["recall_memories"]


def test_the_voice_searches_what_was_said_with_every_filter_a_person_can_say() -> None:
    """Past exchanges are read word for word; a passage's handle comes back with the
    result, so the lookup that takes it back is offered whole."""
    spec = _derived(search_conversations_catalogue_manifest, domain="memory")[
        "search_conversations_tool"
    ]
    assert spec.parameters == (
        "query",
        "said_by",
        "start_date",
        "end_date",
        "around",
        "older_than",
        "max_results",
    )


# ---------------------------------------------------------------------------
# A lookup runs under its host's run identity
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "host",
    [
        VoiceToolHost.phone_call(uuid4()),
        VoiceToolHost.live_session(str(uuid4()), "run-of-the-session"),
    ],
)
async def test_a_lookup_runs_under_its_host_s_run_identity(
    host: VoiceToolHost, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A tool that asks its run who it is (a title search does) gets the host's own run."""
    monkeypatch.setattr(mod, "get_tool_context_store", AsyncMock(return_value=MagicMock()))
    monkeypatch.setattr(mod, "load_owner_identity", AsyncMock(return_value=OwnerIdentity.empty()))
    runtime = await mod._synthetic_runtime(
        user_id=uuid4(),
        language="fr",
        timezone="Europe/Paris",
        display_name="Alex",
        host=host,
        deps=ToolDependencies(db_session=MagicMock()),
        callbacks=[],
    )
    assert run_id_of(runtime.config) == host.spend_run_id
    # The node name the spend is filed under still travels beside it.
    assert runtime.config["metadata"]["langgraph_node"] == host.spend_node


# ---------------------------------------------------------------------------
# The voice withholds from the person what their turn withholds
# ---------------------------------------------------------------------------


@pytest.fixture
def _voice_of_a_person(monkeypatch: pytest.MonkeyPatch) -> dict[str, AsyncMock]:
    """A voice over four real manifests, the account's own reads the only doubles."""
    registry = AgentRegistry()
    for manifest in (
        get_emails_catalogue_manifest,
        get_inbox_analysis_catalogue_manifest,
        search_memories_catalogue_manifest,
        _SMS["list_sms_tool"],
    ):
        registry.register_tool_manifest(manifest)
    domains = {"sms_agent": "sms", "memory_agent": "memory"}
    specs = derive_live_tool_specs(
        registry.list_tool_manifests(), domain_of=lambda m: domains.get(m.agent, "email")
    )
    monkeypatch.setattr(mod, "_SPECS", specs)
    monkeypatch.setattr(mod, "tools_hidden_by_capabilities", AsyncMock(return_value=set()))
    monkeypatch.setattr(mod, "get_global_registry", lambda: registry)
    reads = {
        "connectors": AsyncMock(return_value=frozenset({"google_gmail"})),
        "analysis": AsyncMock(return_value=True),
        "sms_consent": AsyncMock(return_value=True),
    }
    monkeypatch.setattr(mod, "active_connector_types_of", reads["connectors"])
    monkeypatch.setattr(inbox_analysis_availability, "switched_on_by", reads["analysis"])
    monkeypatch.setattr(sms_availability, "_consented", reads["sms_consent"])
    return reads


async def _offered_to(person: UUID | None) -> list[str]:
    specs = await mod.available_live_tools(feature_enabled=True, user_id=person)
    return [spec.name for spec in specs]


async def test_the_voice_withholds_what_the_person_s_turn_withholds(
    _voice_of_a_person: dict[str, AsyncMock],
) -> None:
    """The turn's own door, not a copy of it: an analysis the person left off, a consent
    they did not give — measured on the catalogue 2026-12-15, the voice offered both."""
    person = uuid4()
    assert await _offered_to(person) == [
        "get_emails_tool",
        "get_inbox_analysis_tool",
        "recall_memories",
        "list_sms_tool",
    ]

    _voice_of_a_person["analysis"].return_value = False
    _voice_of_a_person["sms_consent"].return_value = False

    # The SMS adapter leaves with the reads it stands for; nothing of the person's
    # withholds the memory search, so the memories keep their spoken door.
    assert await _offered_to(person) == ["get_emails_tool", "recall_memories"]


async def test_provisioning_asks_nothing_of_any_account(
    _voice_of_a_person: dict[str, AsyncMock],
) -> None:
    """The vendor holds the whole set: each call attaches the person's own."""
    for read in _voice_of_a_person.values():
        read.return_value = False

    assert await _offered_to(None) == [
        "get_emails_tool",
        "get_inbox_analysis_tool",
        "recall_memories",
        "list_sms_tool",
    ]
    assert all(read.await_count == 0 for read in _voice_of_a_person.values())
