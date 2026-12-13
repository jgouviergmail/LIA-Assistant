"""A platform's result envelope is declared once and read in one place (ADR-413, 2026-12-12).

Composio wraps every tool's answer: ``{"successful", "data", "error", "log_id"}``. Read as
the answer, the envelope hid each server's list one level down: a loop over three trails
iterated ONE wrapper, its ``$item.trail_id`` was empty and the server refused the call;
a reference into a YouTube search missed every field (measured on dev, 2026-12-11). The
platform DECLARES its envelope and the adapter reads the answer out of it, before anything
reads the result. A server no platform manages declares none: its answer is read as sent,
byte for byte — the person's own servers and the platform's never interfere.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest

from src.infrastructure.mcp.rate_limit import MCPToolExecutionError
from src.infrastructure.mcp.result_envelope import (
    ResultEnvelope,
    answer_schema,
    open_envelope,
    refusal_facts,
)
from src.infrastructure.mcp.semantic_schema import output_fields_from_schema
from src.infrastructure.mcp.user_tool_adapter import UserMCPToolAdapter
from src.infrastructure.mcp.utils import MCPResultText

pytestmark = [pytest.mark.unit]

ENVELOPE = ResultEnvelope(
    payload_key="data",
    verdict_key="successful",
    error_key="error",
    status_key="status_code",
    request_id_key="log_id",
)
LISTING = {"items": [{"id": {"videoId": "v1"}}, {"id": {"videoId": "v2"}}], "kind": "listing"}


def _wrapped(payload: object, *, successful: bool = True, error: object = None) -> str:
    """An answer as the platform sends it."""
    return json.dumps(
        {"successful": successful, "data": payload, "error": error, "log_id": "log_fixture"}
    )


class TestOpeningTheEnvelope:
    def test_without_a_declared_envelope_the_answer_is_read_as_sent(self) -> None:
        sent = _wrapped(LISTING)

        assert open_envelope(sent, None) is sent

    def test_the_declared_envelope_gives_the_answer_it_wraps(self) -> None:
        assert json.loads(open_envelope(_wrapped(LISTING), ENVELOPE)) == LISTING

    @pytest.mark.parametrize(
        "sent",
        [
            json.dumps({"data": LISTING}),
            json.dumps([{"successful": True, "data": LISTING}]),
            "plain words",
            json.dumps({"successful": True, "data": None}),
        ],
        ids=["no-verdict", "a-list", "text", "no-answer"],
    )
    def test_another_shape_is_read_as_sent_never_guessed(self, sent: str) -> None:
        assert open_envelope(sent, ENVELOPE) is sent

    def test_a_text_answer_stays_text(self) -> None:
        assert open_envelope(_wrapped("Done."), ENVELOPE) == "Done."

    def test_a_declared_failure_is_a_failure(self) -> None:
        with pytest.raises(MCPToolExecutionError, match="quota exhausted"):
            open_envelope(_wrapped({}, successful=False, error="quota exhausted"), ENVELOPE)

    def test_what_the_transport_carried_beside_the_words_is_kept(self) -> None:
        picture = {"type": "image", "data": "aGk=", "mimeType": "image/png"}
        sent = MCPResultText(
            _wrapped(LISTING), text_content="a caveat", blocks=(picture,), meta={"k": 1}
        )

        opened = open_envelope(sent, ENVELOPE)

        assert isinstance(opened, MCPResultText)
        assert json.loads(opened) == LISTING
        assert (opened.text_content, opened.blocks, opened.meta) == (
            "a caveat",
            (picture,),
            {"k": 1},
        )


#: A refusal as the platform sends it (the shape of the 403s of 2026-12-11; the words made up).
REFUSAL = json.dumps(
    {
        "successful": False,
        "data": {"message": "Forbidden for the requested item", "status_code": 403},
        "error": "Forbidden for the requested item",
        "log_id": "log_W5RAqoDGiUuE",
    }
)


class TestARefusalIsSaidByItsFacts:
    """ADR-317, ADR-345: a vendor's refusal is logged by its status and a bounded code,
    never by its words — which quote what the call carried. The envelope says where."""

    def test_the_platform_s_status_and_request_id_are_read(self) -> None:
        error = MCPToolExecutionError("MCP tool error: …", server_text=REFUSAL)

        assert refusal_facts(error, ENVELOPE) == {
            "vendor_status": 403,
            "vendor_request_id": "log_W5RAqoDGiUuE",
        }

    def test_a_declared_failure_carries_its_words_for_the_facts(self) -> None:
        with pytest.raises(MCPToolExecutionError) as raised:
            open_envelope(REFUSAL, ENVELOPE)

        assert refusal_facts(raised.value, ENVELOPE)["vendor_status"] == 403

    @pytest.mark.parametrize(
        ("server_text", "envelope"),
        [(REFUSAL, None), ("plain words", ENVELOPE), (None, ENVELOPE)],
        ids=["no-envelope", "not-json", "no-words"],
    )
    def test_nothing_declared_or_readable_gives_no_fact(
        self, server_text: str | None, envelope: ResultEnvelope | None
    ) -> None:
        error = MCPToolExecutionError("MCP tool error: …", server_text=server_text)

        assert refusal_facts(error, envelope) == {}

    def test_a_value_that_is_no_bounded_code_is_left_out(self) -> None:
        words = json.dumps(
            {
                "successful": False,
                "data": {"status_code": "Forbidden"},
                "log_id": "an id with spaces and words",
            }
        )
        error = MCPToolExecutionError("MCP tool error: …", server_text=words)

        assert refusal_facts(error, ENVELOPE) == {}


#: What the vendor's catalogue declares for AllTrails' trail search: the answer itself —
#: measured equal to the real answer once its envelope is opened (2026-12-12).
TRAILS = {
    "type": "object",
    "properties": {
        "trails": {
            "type": "array",
            "items": {"type": "object", "properties": {"id": {"type": "integer"}}},
        },
        "message": {"type": "string"},
    },
}


class TestWhatAPlatformDeclaresOfAnAnswer:
    """ADR-390 amendment 2026-12-12: a platform's declaration of a tool's answer, read
    through the same envelope its answers come in."""

    def test_a_declaration_of_the_answer_itself_is_the_answer_s(self) -> None:
        assert answer_schema(TRAILS, ENVELOPE) == TRAILS

    def test_a_declaration_of_the_envelope_gives_the_part_holding_the_answer(self) -> None:
        declared = {
            "type": "object",
            "properties": {
                "data": TRAILS,
                "successful": {"type": "boolean"},
                "error": {"type": "string"},
            },
        }

        assert answer_schema(declared, ENVELOPE) == TRAILS

    def test_an_answer_declared_through_its_definitions_keeps_them(self) -> None:
        """How the vendor declares YouTube's, Hacker News' and LinkedIn's answers (measured
        2026-12-12): ``"data": {"$ref": "#/$defs/SearchYouTubeResponse"}``, the nested
        shapes referenced too. What reads the kept answer reaches every nested field."""
        declared = {
            "type": "object",
            "$defs": {
                "SearchResponse": {
                    "type": "object",
                    "properties": {
                        "items": {"type": "array", "items": {"$ref": "#/$defs/Item"}},
                    },
                },
                "Item": {"type": "object", "properties": {"videoId": {"type": "string"}}},
            },
            "properties": {
                "data": {"$ref": "#/$defs/SearchResponse"},
                "successful": {"type": "boolean"},
                "error": {"type": "string"},
            },
        }

        schema = answer_schema(declared, ENVELOPE)

        assert schema is not None
        paths = {field.path for field in output_fields_from_schema(schema)}
        assert "result.items[].videoId" in paths

    @pytest.mark.parametrize(
        "definitions",
        [{}, {"A": {"$ref": "#/$defs/B"}, "B": {"$ref": "#/$defs/A"}}],
        ids=["missing", "cycle"],
    )
    def test_a_reference_reaching_no_shape_describes_nothing(
        self, definitions: dict[str, Any]
    ) -> None:
        declared = {
            "type": "object",
            "$defs": definitions,
            "properties": {"data": {"$ref": "#/$defs/A"}, "successful": {"type": "boolean"}},
        }

        assert answer_schema(declared, ENVELOPE) is None

    def test_an_envelope_whose_answer_is_opaque_describes_nothing(self) -> None:
        declared = {
            "type": "object",
            "properties": {
                "data": {"type": "object"},
                "successful": {"type": "boolean"},
                "error": {"type": "string"},
            },
        }

        assert answer_schema(declared, ENVELOPE) is None

    @pytest.mark.parametrize("declared", [None, "a schema", {}, {"type": "object"}])
    def test_a_declaration_naming_no_field_is_none(self, declared: object) -> None:
        assert answer_schema(declared, ENVELOPE) is None

    def test_without_an_envelope_the_declaration_is_the_answer_s(self) -> None:
        assert answer_schema(TRAILS, None) == TRAILS


async def _called(adapter: UserMCPToolAdapter, sent: str) -> Any:
    """The adapter's own call, its pool answering ``sent``."""
    pool = SimpleNamespace(call_tool=AsyncMock(return_value=sent))
    with patch("src.infrastructure.mcp.user_pool.get_user_mcp_pool", return_value=pool):
        return await adapter._call_server()


def _adapter(envelope: ResultEnvelope | None) -> UserMCPToolAdapter:
    return UserMCPToolAdapter.from_discovered_tool(
        server_id=uuid4(),
        user_id=uuid4(),
        server_name="Videos",
        tool_name="SEARCH_VIDEOS",
        description="Search videos",
        input_schema={},
        result_envelope=envelope,
    )


class TestTheAdapterReadsTheAnswer:
    async def test_a_platform_answer_is_its_items_once_opened(self) -> None:
        output = await _called(_adapter(ENVELOPE), _wrapped(LISTING))

        assert output.structured_data["result"] == LISTING
        assert len(output.registry_updates) == 2, "one item per video, never one wrapper"
        assert output.metadata["mcp_result_collection_path"] == "result.items"

    async def test_the_same_words_from_a_personal_server_are_read_as_sent(self) -> None:
        sent = _wrapped(LISTING)

        output = await _called(_adapter(None), sent)

        assert output.structured_data["result"] == json.loads(sent)
        assert len(output.registry_updates) == 1, "the person's own server: unchanged"

    async def test_a_declared_failure_fails_like_a_server_error(self) -> None:
        with pytest.raises(MCPToolExecutionError):
            await _called(_adapter(ENVELOPE), _wrapped({}, successful=False, error="refused"))


def _server(managed_by: str | None) -> MagicMock:
    server = MagicMock(user_id=uuid4(), managed_by=managed_by, auth_type="none")
    server.id = UUID(int=7)
    server.name = "Videos"
    server.url = "https://mcp.example.test/videos"
    server.timeout_seconds = 30
    server.hitl_required = False
    server.domain_description = "Videos"
    server.iterative_mode = False
    return server


def _entry(server: MagicMock) -> Any:
    from src.infrastructure.mcp.user_pool import PoolEntry

    return PoolEntry(
        user_id=server.user_id,
        server_id=server.id,
        last_used=0,
        tools=[{"name": "SEARCH_VIDEOS", "description": "Search", "input_schema": {}}],
    )


class TestEachServerCarriesItsPlatformsEnvelope:
    @pytest.mark.parametrize(
        ("managed_by", "expected"),
        [("composio", "declared"), (None, None), ("retired_platform", None)],
        ids=["platform", "personal", "unknown-platform"],
    )
    def test_the_declaration_names_the_envelope(
        self, managed_by: str | None, expected: str | None
    ) -> None:
        from src.domains.user_mcp.platforms import PLATFORMS, ManagedPlatform, result_envelope_of

        declared = PLATFORMS[ManagedPlatform.COMPOSIO].result_envelope

        assert declared == ENVELOPE
        assert result_envelope_of(_server(managed_by)) == (declared if expected else None)

    @pytest.mark.parametrize("iterative", [False, True], ids=["standard", "iterative"])
    @pytest.mark.parametrize(
        ("managed_by", "items"), [("composio", 2), (None, 1)], ids=["platform", "personal"]
    )
    async def test_every_registered_tool_reads_its_servers_answers_so(
        self, iterative: bool, managed_by: str | None, items: int
    ) -> None:
        """Registered as a run registers it, the tool opens its platform's envelope — or
        reads the very same words as sent when the server is the person's own."""
        from src.core.context import UserMCPToolsContext
        from src.infrastructure.mcp import user_context

        server = _server(managed_by)
        ctx = UserMCPToolsContext(server_domains={"Videos": "mcp_videos"})
        register = (
            user_context._register_user_iterative_server
            if iterative
            else user_context._register_user_standard_server
        )

        register(server, _entry(server), server.user_id, ctx, False, {}, "mcp_videos")

        adapters = [
            tool for tool in ctx.tool_instances.values() if isinstance(tool, UserMCPToolAdapter)
        ]
        assert len(adapters) == 1, "the server registered its tool"
        output = await _called(adapters[0], _wrapped(LISTING))
        assert len(output.registry_updates) == items
