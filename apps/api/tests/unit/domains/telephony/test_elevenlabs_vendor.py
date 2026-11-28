"""ElevenLabs behind the telephony seam: what it writes on its wire, what it reads back (ADR-393).

The dial path, the wizard and the tools' provisioning are proven through the
seam in their own suites (``test_initiate_call``, ``test_connector_service``,
``test_live_tools``…); this file holds the vendor's own facts — the shapes it
sends and the readings it gives back.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from src.domains.connectors.models import ConnectorType
from src.domains.telephony.agent_prompt import agent_config_fingerprint, build_agent_config
from src.domains.telephony.elevenlabs_vendor import (
    ELEVENLABS_TOOLBOX,
    SIGNATURE_HEADER,
    ElevenLabsTelephony,
    conversation_override,
)
from src.domains.telephony.mandates import MandateOverride
from src.domains.telephony.schemas import OutboundCallResult
from src.domains.telephony.vendor import DialRequest
from src.domains.voice_sessions.tool_sets import SetRepair
from tests.helpers.telephony_vendors import elevenlabs_connector, phone_line

pytestmark = pytest.mark.unit


class _Client:
    """The ElevenLabs client, recording what the vendor seam asks of it."""

    def __init__(self, **answers: Any) -> None:
        self.calls: list[tuple[str, Any]] = []
        self._answers = answers

    async def initiate_outbound_call(self, **kwargs: Any) -> OutboundCallResult:
        self.calls.append(("dial", kwargs))
        return self._answers["dial"]

    async def get_conversation_status(self, conversation_id: str) -> str:
        self.calls.append(("status", conversation_id))
        return str(self._answers["status"])

    async def get_agent(self, agent_id: str) -> dict[str, Any]:
        self.calls.append(("agent", agent_id))
        return dict(self._answers["agent"])

    async def delete_agent(self, agent_id: str) -> None:
        self.calls.append(("delete_agent", agent_id))

    async def delete_tool(self, tool_id: str) -> None:
        self.calls.append(("delete_tool", tool_id))

    async def list_tools(self, kind: str) -> list[dict[str, Any]]:
        self.calls.append(("list_tools", kind))
        return list(self._answers["tools"])

    async def update_tool(self, tool_id: str, body: dict[str, Any]) -> None:
        self.calls.append(("update_tool", tool_id))

    async def create_tool(self, body: dict[str, Any]) -> str:
        self.calls.append(("create_tool", body["tool_config"]["name"]))
        return "tool_new"


def _vendor(client: _Client) -> ElevenLabsTelephony:
    return ElevenLabsTelephony(client_factory=lambda _key: client)  # type: ignore[arg-type, return-value]


def _line() -> Any:
    return phone_line(elevenlabs_connector())


# -- what the vendor declares -------------------------------------------------------------------


def test_the_vendor_declares_its_connector_its_names_and_its_webhook() -> None:
    vendor = ElevenLabsTelephony()

    assert vendor.connector_type is ConnectorType.ELEVENLABS_TELEPHONY
    assert (vendor.service_name, vendor.display_name) == ("elevenlabs", "ElevenLabs")
    assert vendor.signature_header == SIGNATURE_HEADER == "ElevenLabs-Signature"
    # The workspace's webhook is created by hand on the portal: its secret is the person's.
    assert vendor.webhook_secret_from_person is True


def test_the_agents_fingerprint_is_the_one_its_sync_has_always_compared() -> None:
    config = build_agent_config("fr", "Alex", ELEVENLABS_TOOLBOX)

    # A connector activated before the seam must not drift because of it.
    assert ElevenLabsTelephony().agent_fingerprint(
        config, webhook_secret="whsec"
    ) == agent_config_fingerprint(config)
    assert ElevenLabsTelephony().agent_fingerprint(
        config, webhook_secret="another"
    ) == agent_config_fingerprint(config)


# -- the mandate on the wire -------------------------------------------------------------------


def test_an_override_travels_as_the_prompt_and_the_greeting_and_nothing_else() -> None:
    wire = conversation_override(MandateOverride(prompt="OWNER RULES", first_message="Bonjour"))

    # The language, the duration cap and the tools are the portal's or the
    # agent's (owner decision 2026-09-16): the vendor refuses tool ids here.
    assert wire == {"agent": {"prompt": {"prompt": "OWNER RULES"}, "first_message": "Bonjour"}}


def test_the_baked_mandate_sends_no_override() -> None:
    assert conversation_override(None) is None


async def test_a_dial_sends_the_line_the_request_and_the_rendered_override() -> None:
    client = _Client(
        dial=OutboundCallResult(success=True, conversation_id="conv_1", call_sid="CA1")
    )
    call_id = uuid4()

    answer = await _vendor(client).dial(
        _line(),
        DialRequest(
            call_id=call_id,
            to_number="+33612345678",
            dynamic_variables={"call_id": str(call_id), "objective": "x"},
            override=MandateOverride(prompt="P", first_message="G"),
            ringing_timeout_seconds=42,
        ),
    )

    assert client.calls == [
        (
            "dial",
            {
                "agent_id": "ag_1",
                "agent_phone_number_id": "pn_1",
                "to_number": "+33612345678",
                "dynamic_variables": {"call_id": str(call_id), "objective": "x"},
                "ringing_timeout_secs": 42,
                "conversation_config_override": {
                    "agent": {"prompt": {"prompt": "P"}, "first_message": "G"}
                },
            },
        )
    ]
    assert (answer.accepted, answer.conversation_id, answer.message) == (True, "conv_1", None)


async def test_a_dial_the_vendor_declines_in_its_body_is_an_answer_not_a_refusal() -> None:
    # The vendor answers 200 with `success: false`: the seam hands the verdict
    # and the words back; what it MEANS is the dial path's.
    client = _Client(dial=OutboundCallResult(success=False, message="unverified number"))

    answer = await _vendor(client).dial(
        _line(),
        DialRequest(
            call_id=uuid4(),
            to_number="+33612345678",
            dynamic_variables={},
            override=None,
            ringing_timeout_seconds=30,
        ),
    )

    assert (answer.accepted, answer.conversation_id, answer.message) == (
        False,
        None,
        "unverified number",
    )
    assert client.calls[0][1]["conversation_config_override"] is None


# -- the probe ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status", "ended"),
    [
        ("done", True),
        ("failed", True),
        # « processing » = ended, the transcript still being prepared.
        ("processing", True),
        ("initiated", False),
        ("in-progress", False),
        ("", False),
        ("a status nobody documented", False),
    ],
)
async def test_a_conversation_is_over_only_on_a_status_that_says_so(
    status: str, ended: bool
) -> None:
    probe = await _vendor(_Client(status=status)).probe_conversation(_line(), "conv_1")

    assert (probe.ended, probe.status) == (ended, status)


# -- the agent ----------------------------------------------------------------------------------


async def test_the_agent_is_read_once_with_the_tools_it_carries() -> None:
    agent = {
        "conversation_config": {
            "agent": {"prompt": {"tool_ids": ["tool_a", "tool_b"]}},
            "tts": {"model_id": "eleven_flash_v2_5"},
        }
    }
    client = _Client(agent=agent)

    state = await _vendor(client).read_agent(_line())

    assert state.tool_ids == ("tool_a", "tool_b")
    # The same reading serves the cue palette: no second request.
    assert state.raw == agent
    assert client.calls == [("agent", "ag_1")]


async def test_an_agent_naming_no_tool_carries_none() -> None:
    state = await _vendor(_Client(agent={"conversation_config": {}})).read_agent(_line())

    assert state.tool_ids == ()


# -- what LIA created in the workspace -----------------------------------------------------------


async def test_a_release_deletes_the_agent_then_the_tools_it_referenced() -> None:
    client = _Client()

    await _vendor(client).release("sk", agent_id="ag_1", tool_ids=["tool_a", "tool_b"])

    assert client.calls == [
        ("delete_agent", "ag_1"),
        ("delete_tool", "tool_a"),
        ("delete_tool", "tool_b"),
    ]


async def test_a_release_without_an_agent_still_removes_the_tools() -> None:
    client = _Client()

    await _vendor(client).release("sk", agent_id=None, tool_ids=["tool_a"])

    assert client.calls == [("delete_tool", "tool_a")]


# -- the call-back tools --------------------------------------------------------------------------


def _body(vendor: ElevenLabsTelephony, name: str = "get_events_tool") -> dict[str, Any]:
    return vendor.tool_body(
        name=name,
        description="Reads the calendar.",
        url=f"https://lia.example.test/api/v1/telephony/tools/{name}",
        token="tok",
        parameters=(),
        timeout_seconds=20,
    )


def test_the_arguments_of_a_call_back_are_the_posted_object_minus_the_calls_id() -> None:
    def _never_read() -> Any:
        raise AssertionError("the vendor posts typed values: no declaration is read")

    arguments = ElevenLabsTelephony().tool_arguments(
        {"call_id": "c-1", "query": "dentist", "limit": 3, "tags": ["a", "b"]}, _never_read
    )

    assert arguments == {"query": "dentist", "limit": 3, "tags": ["a", "b"]}


def test_a_set_reads_the_same_whatever_the_order_of_its_tools() -> None:
    vendor = ElevenLabsTelephony()
    first, second = _body(vendor, "get_events_tool"), _body(vendor, "get_tasks_tool")

    assert vendor.tools_fingerprint([first, second]) == vendor.tools_fingerprint([second, first])
    assert vendor.tools_fingerprint([first]) != vendor.tools_fingerprint([second])


async def test_a_recorded_set_is_held_against_one_listing_of_the_workspaces_webhook_tools() -> None:
    vendor_tools = [{"id": "tool_a", "tool_config": _body(ElevenLabsTelephony())["tool_config"]}]
    client = _Client(tools=vendor_tools)
    vendor = _vendor(client)

    repair = await vendor.hold_tools("sk", ["tool_a"], [_body(vendor)])

    assert repair == SetRepair(ids=("tool_a",), recreated=(), rewritten=())
    # The phone's tools are WEBHOOK tools: the browser's client tools are never read here.
    assert client.calls == [("list_tools", "webhook")]


async def test_a_tool_the_workspace_lost_is_re_created_in_its_position() -> None:
    client = _Client(tools=[])
    vendor = _vendor(client)

    repair = await vendor.hold_tools("sk", ["tool_gone"], [_body(vendor)])

    assert repair.ids == ("tool_new",) and repair.recreated == ("tool_new",)
    assert ("create_tool", "get_events_tool") in client.calls


# -- the post-call event --------------------------------------------------------------------------


def test_the_post_call_payload_is_the_calls_record_itself() -> None:
    payload = {"type": "post_call_transcription", "data": {"agent_id": "ag_1"}}

    # One event per call, already in the shape ``payload.py`` reads.
    assert ElevenLabsTelephony().call_record(payload) is payload
