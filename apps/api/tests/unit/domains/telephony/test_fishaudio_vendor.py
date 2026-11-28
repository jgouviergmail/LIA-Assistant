"""Fish Audio behind the telephony seam (ADR-393).

Run against the stateful fake of the Agents API
(``tests/helpers/fishaudio_agents_vendor``), which reproduces what the real API
answered on 2026-11-18. No call could be placed for this proof — the test
account holds no number — so what is proven here is everything LIA SENDS and
everything it READS, on shapes measured on the real API or stated by its
documentation; the dial path, the wizard and the webhook route are proven
through the seam in their own suites.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import httpx
import pytest

from src.core.config import settings
from src.core.constants import LIVE_DELEGATION_TOOL_NAME
from src.core.vendor_refusal import VoiceVendorRefusal
from src.domains.connectors.models import ConnectorType
from src.domains.telephony.agent_prompt import build_agent_config
from src.domains.telephony.call_facts import read_call_facts
from src.domains.telephony.fishaudio_vendor import (
    FISHAUDIO_TOOLBOX,
    SIGNATURE_HEADER,
    FishAudioTelephony,
    agent_config_body,
    call_record,
    post_call_url,
    verify_signature,
    webhook_tool_body,
)
from src.domains.telephony.mandates import MandateOverride
from src.domains.telephony.models import CallKind, PhoneCallStatus
from src.domains.telephony.payload import (
    callee_spoke,
    extract_call_seconds,
    extract_transcript_summary,
    extract_transcript_text,
    map_status,
    nested,
)
from src.domains.telephony.tool_wire import LiveToolParameter
from src.domains.telephony.vendor import AgentNotReady, DialRequest, PhoneLine
from src.domains.telephony.webhook_handler import extract_agent_id, extract_call_id
from src.domains.voice.expressive_cues import NO_CUES
from src.domains.voice_sessions.transcript import VoiceTranscript
from src.infrastructure.llm.providers.fishaudio_agents import FishAudioAgentsClient
from tests.helpers.fishaudio_agents_vendor import FishAudioVendor

pytestmark = pytest.mark.unit

KEY = "sk-fish-test"
SECRET = "whsec-drawn-by-lia"
PUBLIC_API = "https://lia-back.example.org"


@pytest.fixture(autouse=True)
def _public_callback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "api_url", PUBLIC_API)
    monkeypatch.setattr(settings, "telephony_callback_base_url", "", raising=False)


def _telephony(vendor: FishAudioVendor) -> FishAudioTelephony:
    return FishAudioTelephony(
        client_factory=lambda key: FishAudioAgentsClient(key, transport=httpx.MockTransport(vendor))
    )


def _config() -> Any:
    return build_agent_config("fr", "Alex", FISHAUDIO_TOOLBOX)


async def _provisioned(vendor: FishAudioVendor) -> PhoneLine:
    agent_id = await _telephony(vendor).provision_agent(KEY, _config(), webhook_secret=SECRET)
    vendor.add_phone_number("pn_1", "+14155550100")
    return PhoneLine(
        connector=object(),  # type: ignore[arg-type]
        agent_id=agent_id,
        phone_number_id="pn_1",
        api_key=KEY,
        webhook_secret=SECRET,
    )


# -- what the vendor declares ---------------------------------------------------------------


def test_the_vendor_declares_its_connector_its_names_and_who_draws_the_secret() -> None:
    vendor = FishAudioTelephony()

    assert vendor.connector_type is ConnectorType.FISHAUDIO_TELEPHONY
    assert (vendor.service_name, vendor.display_name) == ("fishaudio", "Fish Audio")
    assert vendor.signature_header == SIGNATURE_HEADER == "X-Fish-Webhook-Signature"
    # LIA writes the webhook on the agent itself: the secret is LIA's to draw.
    assert vendor.webhook_secret_from_person is False


def test_the_agent_holds_one_system_tool_and_no_voicemail_tool() -> None:
    # Measured 2026-11-18: `_end_call`, and answering-machine detection removed.
    assert (FISHAUDIO_TOOLBOX.hang_up, FISHAUDIO_TOOLBOX.voicemail) == ("_end_call", None)
    assert FishAudioTelephony().agent_toolbox is FISHAUDIO_TOOLBOX


# -- the agent LIA provisions ---------------------------------------------------------------


def test_the_agents_configuration_is_lias_own_and_records_nothing() -> None:
    config = _config()

    body = agent_config_body(config, webhook_secret=SECRET)

    assert body["prompt"] == {
        "system_prompt": config.system_prompt,
        "first_message_mode": "fixed",
        "first_message": config.first_message,
    }
    # D-8: no recording, ever — written on the agent, a call cannot ask for it.
    assert body["conversation"] == {"record_audio": False}
    assert body["webhooks"] == {
        "post_call": [{"url": f"{PUBLIC_API}/api/v1/telephony/webhook/fishaudio", "secret": SECRET}]
    }
    assert body["tools"] == {"system_tools": {"hang_up_call": True}}
    # The model, the voice, the language and the duration cap are the portal's.
    assert set(body) == {"prompt", "conversation", "analysis", "webhooks", "tools"}


def test_the_data_contract_travels_in_the_vendors_field_types() -> None:
    config = _config()

    fields = agent_config_body(config, webhook_secret=SECRET)["analysis"]["data_fields"]

    assert [field["name"] for field in fields] == [f["identifier"] for f in config.data_collection]
    assert {field["type"] for field in fields} == {"boolean", "text"}
    by_name = {field["name"]: field for field in fields}
    assert by_name["agreed"]["type"] == "boolean"
    assert by_name["notes"]["type"] == "text"
    assert all(field["description"] for field in fields)


def test_the_post_call_url_follows_the_declared_callback_base(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "telephony_callback_base_url", "https://tunnel.example.org/")

    assert post_call_url() == "https://tunnel.example.org/api/v1/telephony/webhook/fishaudio"


def test_the_fingerprint_follows_what_is_written_and_never_carries_the_secret() -> None:
    vendor = FishAudioTelephony()
    config = _config()
    reference = vendor.agent_fingerprint(config, webhook_secret=SECRET)

    assert reference == vendor.agent_fingerprint(config, webhook_secret=SECRET)
    # A rotated secret, another greeting, another prompt: each is a drift.
    assert reference != vendor.agent_fingerprint(config, webhook_secret="another")
    assert reference != vendor.agent_fingerprint(
        build_agent_config("en", "Alex", FISHAUDIO_TOOLBOX), webhook_secret=SECRET
    )
    assert SECRET not in reference


def test_a_moved_callback_host_is_a_drift(monkeypatch: pytest.MonkeyPatch) -> None:
    vendor = FishAudioTelephony()
    before = vendor.agent_fingerprint(_config(), webhook_secret=SECRET)
    monkeypatch.setattr(settings, "api_url", "https://another.example.org")

    assert vendor.agent_fingerprint(_config(), webhook_secret=SECRET) != before


async def test_an_agent_is_created_published_and_opened_to_the_two_overrides_a_mandate_uses() -> (
    None
):
    vendor = FishAudioVendor()

    line = await _provisioned(vendor)

    agent = vendor.agents[line.agent_id]
    live = vendor.live_config(line.agent_id)
    assert agent["name"] == "LIA telephony — Alex"
    # A call runs the PUBLISHED version: the agent is live when activation returns.
    assert live["prompt"]["first_message_mode"] == "fixed"
    assert live["conversation"]["record_audio"] is False
    assert live["webhooks"]["post_call"][0]["url"].endswith("/telephony/webhook/fishaudio")
    assert live["tools"]["system_tools"]["hang_up_call"] is True
    # Only what a mandate renders per call is opened: the prompt and the greeting.
    assert agent["overrides_allowed"] == ["system_prompt", "first_message"]


async def test_an_agent_that_cannot_be_published_is_not_left_behind() -> None:
    vendor = FishAudioVendor()
    vendor.refusals[("POST", "/publish")] = 500

    with pytest.raises(VoiceVendorRefusal):
        await _telephony(vendor).provision_agent(KEY, _config(), webhook_secret=SECRET)

    assert vendor.agents == {}


async def test_a_sync_publishes_lias_configuration_over_the_live_version() -> None:
    vendor = FishAudioVendor()
    line = await _provisioned(vendor)
    versions = len(vendor.agents[line.agent_id]["versions"])

    await _telephony(vendor).update_agent(line, build_agent_config("en", "Alex", FISHAUDIO_TOOLBOX))

    agent = vendor.agents[line.agent_id]
    assert len(agent["versions"]) == versions + 1
    assert vendor.live_config(line.agent_id)["prompt"]["first_message"] == (
        build_agent_config("en", "Alex", FISHAUDIO_TOOLBOX).first_message
    )
    # The secret the connector stores is the one written again.
    publish = [body for method, path, body in vendor.calls if path.endswith("/publish")][-1]
    assert publish["config"]["webhooks"]["post_call"][0]["secret"] == SECRET
    assert publish["expected_config_hash"]


async def test_a_sync_never_publishes_edits_the_person_left_unpublished() -> None:
    vendor = FishAudioVendor()
    line = await _provisioned(vendor)
    # The person changed the voice on the portal and did not publish it.
    vendor.agents[line.agent_id]["draft"]["voice"] = {"voice_id": "theirs"}
    versions = len(vendor.agents[line.agent_id]["versions"])

    with pytest.raises(AgentNotReady) as refusal:
        await _telephony(vendor).update_agent(line, _config())

    assert refusal.value.reason == "draft_pending"
    assert len(vendor.agents[line.agent_id]["versions"]) == versions


async def test_a_sync_restores_an_override_permission_the_agent_lost() -> None:
    vendor = FishAudioVendor()
    line = await _provisioned(vendor)
    vendor.agents[line.agent_id]["overrides_allowed"] = ["voice_id"]

    await _telephony(vendor).update_agent(line, _config())

    # What the person allowed is kept; what a mandate needs is given back.
    assert vendor.agents[line.agent_id]["overrides_allowed"] == [
        "voice_id",
        "system_prompt",
        "first_message",
    ]


# -- the tools an agent carries --------------------------------------------------------------


async def test_the_agent_is_read_as_the_version_calls_run() -> None:
    vendor = FishAudioVendor()
    line = await _provisioned(vendor)
    tool_id = vendor.add_tool({"name": "get_events_tool", "tool_type": "webhook"})
    # A draft naming a tool nobody published is NOT what a call would carry.
    vendor.agents[line.agent_id]["draft"]["tools"]["tool_ids"] = [tool_id]

    state = await _telephony(vendor).read_agent(line)

    assert state.tool_ids == ()


async def test_an_agent_never_published_is_the_persons_to_publish() -> None:
    vendor = FishAudioVendor()
    vendor.add_agent("a" * 32, published=False)
    line = PhoneLine(connector=object(), agent_id="a" * 32, phone_number_id="pn", api_key=KEY)  # type: ignore[arg-type]

    with pytest.raises(AgentNotReady) as refusal:
        await _telephony(vendor).read_agent(line)

    assert refusal.value.reason == "unpublished"


async def test_tools_are_attached_and_detached_by_one_publication_each() -> None:
    vendor = FishAudioVendor()
    line = await _provisioned(vendor)
    telephony = _telephony(vendor)
    first = vendor.add_tool({"name": "get_events_tool", "tool_type": "webhook"})
    second = vendor.add_tool({"name": "get_tasks_tool", "tool_type": "webhook"})
    versions = len(vendor.agents[line.agent_id]["versions"])

    await telephony.set_agent_tools(line, [first, second])
    assert (await telephony.read_agent(line)).tool_ids == (first, second)
    assert vendor.live_config(line.agent_id)["tools"]["enabled"] is True

    await telephony.set_agent_tools(line, [])
    assert (await telephony.read_agent(line)).tool_ids == ()
    assert len(vendor.agents[line.agent_id]["versions"]) == versions + 2
    # The agent's own system tool survives every publication of its tools.
    assert vendor.live_config(line.agent_id)["tools"]["system_tools"]["hang_up_call"] is True


async def test_an_agent_already_carrying_the_tools_is_not_published_again() -> None:
    vendor = FishAudioVendor()
    line = await _provisioned(vendor)
    telephony = _telephony(vendor)
    tool_id = vendor.add_tool({"name": "get_events_tool", "tool_type": "webhook"})
    await telephony.set_agent_tools(line, [tool_id])
    versions = len(vendor.agents[line.agent_id]["versions"])

    await telephony.set_agent_tools(line, [tool_id])

    assert len(vendor.agents[line.agent_id]["versions"]) == versions


async def test_tools_are_never_attached_by_publishing_the_persons_pending_edits() -> None:
    vendor = FishAudioVendor()
    line = await _provisioned(vendor)
    tool_id = vendor.add_tool({"name": "get_events_tool", "tool_type": "webhook"})
    vendor.agents[line.agent_id]["draft"]["voice"] = {"voice_id": "theirs"}

    with pytest.raises(AgentNotReady) as refusal:
        await _telephony(vendor).set_agent_tools(line, [tool_id])

    assert refusal.value.reason == "draft_pending"
    assert (await _telephony(vendor).read_agent(line)).tool_ids == ()


async def test_the_agent_has_no_cue_palette_to_write() -> None:
    vendor = FishAudioVendor()
    line = await _provisioned(vendor)
    calls = len(vendor.calls)

    dialect = await _telephony(vendor).arm_expression(line, CallKind.SELF, None)

    assert dialect is NO_CUES
    assert len(vendor.calls) == calls


# -- the call --------------------------------------------------------------------------------


def _request(call_id: Any, *, override: MandateOverride | None = None) -> DialRequest:
    return DialRequest(
        call_id=call_id,
        to_number="+14155550123",
        dynamic_variables={"call_id": str(call_id), "objective": "book a table"},
        override=override,
        ringing_timeout_seconds=30,
    )


async def test_a_dial_names_its_call_twice_and_is_idempotent_on_the_calls_own_id() -> None:
    vendor = FishAudioVendor()
    line = await _provisioned(vendor)
    call_id = uuid4()

    answer = await _telephony(vendor).dial(line, _request(call_id))
    again = await _telephony(vendor).dial(line, _request(call_id))

    session = vendor.sessions[str(answer.conversation_id)]
    assert answer.accepted is True and again.conversation_id == answer.conversation_id
    assert len(vendor.sessions) == 1  # a dial whose answer was lost is never a second call
    sent = session["request"]
    assert sent["agent_id"] == line.agent_id and sent["phone_number_id"] == "pn_1"
    assert sent["to_number"] == "+14155550123"
    # The tools read it as a variable; the post-call event echoes it as metadata.
    assert sent["dynamic_variables"]["call_id"] == str(call_id)
    assert sent["metadata"] == {"call_id": str(call_id)}
    assert "overrides" not in sent


async def test_a_mandate_travels_as_the_two_overrides_the_agent_allows() -> None:
    vendor = FishAudioVendor()
    line = await _provisioned(vendor)

    answer = await _telephony(vendor).dial(
        line, _request(uuid4(), override=MandateOverride(prompt="OWNER RULES", first_message="Hi"))
    )

    sent = vendor.sessions[str(answer.conversation_id)]["request"]
    assert sent["overrides"] == {"system_prompt": "OWNER RULES", "first_message": "Hi"}


async def test_a_refused_dial_is_a_vendor_refusal_carrying_its_status() -> None:
    vendor = FishAudioVendor()
    line = await _provisioned(vendor)
    vendor.phone_numbers.clear()

    with pytest.raises(VoiceVendorRefusal) as refusal:
        await _telephony(vendor).dial(line, _request(uuid4()))

    assert refusal.value.status_code == 404 and refusal.value.is_auth_error is False


@pytest.mark.parametrize(
    ("status", "ended"),
    [
        ("pending", False),
        ("active", False),
        ("completed", True),
        ("failed", True),
        ("unknown", False),
    ],
)
async def test_a_call_is_over_only_on_a_status_that_says_a_conversation_ended_or_never_was(
    status: str, ended: bool
) -> None:
    vendor = FishAudioVendor()
    line = await _provisioned(vendor)
    answer = await _telephony(vendor).dial(line, _request(uuid4()))
    vendor.sessions[str(answer.conversation_id)]["status"] = status

    probe = await _telephony(vendor).probe_conversation(line, str(answer.conversation_id))

    assert (probe.ended, probe.status) == (ended, status)


async def test_a_session_the_vendor_no_longer_holds_is_a_404_refusal() -> None:
    vendor = FishAudioVendor()
    line = await _provisioned(vendor)

    with pytest.raises(VoiceVendorRefusal) as refusal:
        await _telephony(vendor).probe_conversation(line, "sess_gone")

    assert refusal.value.status_code == 404


# -- the wizard -------------------------------------------------------------------------------


async def test_a_key_is_valid_when_the_vendor_accepts_it() -> None:
    vendor = FishAudioVendor()

    assert await _telephony(vendor).validate_key(KEY) is True
    assert await _telephony(vendor).validate_key("sk-wrong") is False


async def test_only_the_numbers_an_agent_can_call_from_are_offered() -> None:
    vendor = FishAudioVendor()
    vendor.add_phone_number("pn_ok", "+14155550100")
    vendor.add_phone_number("pn_sip", "+33123456789", provider="sip")
    vendor.add_phone_number("pn_inbound", "+33198765432", provider="sip", supports_outbound=False)
    vendor.add_phone_number("pn_broken", "+14155550101", status="error")
    vendor.add_phone_number("pn_whatsapp", "+14155550102", provider="whatsapp")

    numbers = await _telephony(vendor).list_numbers(KEY)

    assert [(n.phone_number_id, n.phone_number, n.provider) for n in numbers] == [
        ("pn_ok", "+14155550100", "twilio"),
        ("pn_sip", "+33123456789", "sip"),
    ]


async def test_a_release_deletes_the_agent_then_its_tools() -> None:
    vendor = FishAudioVendor()
    line = await _provisioned(vendor)
    tool_id = vendor.add_tool({"name": "get_events_tool", "tool_type": "webhook"})
    await _telephony(vendor).set_agent_tools(line, [tool_id])

    await _telephony(vendor).release(KEY, agent_id=line.agent_id, tool_ids=[tool_id])

    # A tool an agent names cannot be deleted: the agent goes first.
    assert line.agent_id not in vendor.agents
    assert tool_id not in vendor.tools


# -- the call-back tools ------------------------------------------------------------------------

PARAMETERS = (
    LiveToolParameter(name="query", type="string", description="What to look for.", required=True),
    LiveToolParameter(name="limit", type="integer", description="How many.", required=False),
    LiveToolParameter(
        name="tags", type="array", description="Tags.", required=False, items_type="string"
    ),
    LiveToolParameter(
        name="order", type="string", description="Order.", required=False, enum=("asc", "desc")
    ),
    LiveToolParameter(name="exact", type="boolean", description="Exact match.", required=False),
)


def _tool(**overrides: Any) -> dict[str, Any]:
    arguments: dict[str, Any] = {
        "name": "get_events_tool",
        "description": "Reads the calendar.",
        "url": f"{PUBLIC_API}/api/v1/telephony/tools/get_events_tool",
        "token": "tok",
        "parameters": PARAMETERS,
        "timeout_seconds": 20,
    }
    arguments.update(overrides)
    return webhook_tool_body(**arguments)


def test_a_tool_is_a_webhook_presenting_the_token_as_a_secret_header() -> None:
    body = _tool()

    assert body["tool_type"] == "webhook"
    assert (body["method"], body["url"]) == (
        "POST",
        f"{PUBLIC_API}/api/v1/telephony/tools/get_events_tool",
    )
    assert body["content_type"] == "application/json"
    assert body["headers"] == [{"name": "X-LIA-Tool-Secret", "value": "tok", "kind": "custom"}]
    assert (body["execution_mode"], body["timeout_seconds"]) == ("blocking", 20)


def test_the_body_template_carries_every_argument_inside_a_string_and_the_calls_id() -> None:
    """Measured 2026-11-18: a value in a JSON string is escaped, an absent one is
    empty; outside a string an absent argument leaves the body INVALID."""
    template = _tool()["body_template"]

    assert json.loads(template) == {
        "call_id": "{{call_id}}",
        "query": "{{query}}",
        "limit": "{{limit}}",
        "tags": "{{tags}}",
        "order": "{{order}}",
        "exact": "{{exact}}",
    }


def test_the_schema_the_model_reads_is_typed_closed_and_names_no_call() -> None:
    schema = _tool()["parameters"]

    assert schema["required"] == ["query"]
    # An undeclared argument would win over the dial's variable of the same name.
    assert schema["additionalProperties"] is False
    assert "call_id" not in schema["properties"]
    assert schema["properties"]["limit"] == {"type": "integer", "description": "How many."}
    assert schema["properties"]["order"]["enum"] == ["asc", "desc"]
    assert schema["properties"]["tags"]["items"] == {"type": "string", "description": "One value."}


def test_a_tool_never_exposes_a_parameter_named_like_the_calls_id() -> None:
    stolen = LiveToolParameter(name="call_id", type="string", description="x", required=False)

    with pytest.raises(ValueError, match="call_id"):
        _tool(parameters=(stolen,))


@pytest.mark.parametrize(
    ("asynchronous", "asked", "mode", "held"),
    [
        (False, 20, "blocking", 20),
        (False, 600, "blocking", 120),
        (True, 240, "background", 240),
        (True, 900, "background", 300),
    ],
)
def test_a_wait_is_held_to_the_bound_of_its_execution_mode(
    asynchronous: bool, asked: int, mode: str, held: int
) -> None:
    body = _tool(timeout_seconds=asked, asynchronous=asynchronous)

    assert (body["execution_mode"], body["timeout_seconds"]) == (mode, held)


def test_a_set_reads_the_same_in_any_order_and_drifts_on_a_rotated_token() -> None:
    vendor = FishAudioTelephony()
    first, second = _tool(), _tool(name="get_tasks_tool")

    assert vendor.tools_fingerprint([first, second]) == vendor.tools_fingerprint([second, first])
    assert vendor.tools_fingerprint([first]) != vendor.tools_fingerprint([_tool(token="rotated")])


def _declared() -> tuple[LiveToolParameter, ...]:
    return PARAMETERS


def test_arguments_are_read_back_typed_from_the_strings_the_template_carried() -> None:
    """The body below is what the real vendor posted for a model's call
    (measured 2026-11-18 through an echo endpoint)."""
    posted = {
        "call_id": "11111111-2222-3333-4444-555555555555",
        "query": 'pomme\n"rouge"',
        "limit": "3",
        "tags": '["fruit","pomme"]',
        "order": "",
        "exact": "false",
    }

    arguments = FishAudioTelephony().tool_arguments(posted, _declared)

    assert arguments == {
        "query": 'pomme\n"rouge"',
        "limit": 3,
        "tags": ["fruit", "pomme"],
        "exact": False,
    }


def test_an_argument_the_template_left_empty_is_an_argument_the_model_did_not_give() -> None:
    arguments = FishAudioTelephony().tool_arguments(
        {"call_id": "c", "query": "", "limit": "", "tags": "", "exact": ""}, _declared
    )

    assert arguments == {}


def test_what_the_tool_did_not_declare_never_reaches_it() -> None:
    arguments = FishAudioTelephony().tool_arguments(
        {"call_id": "c", "query": "x", "user_id": "someone-else", "limit": "2"}, _declared
    )

    assert arguments == {"query": "x", "limit": 2}


def test_a_value_that_does_not_read_as_its_type_is_left_to_the_tools_own_validation() -> None:
    arguments = FishAudioTelephony().tool_arguments(
        {"query": "x", "limit": "many", "tags": "fruit, pomme", "exact": "perhaps"}, _declared
    )

    assert arguments == {"query": "x", "limit": "many", "tags": "fruit, pomme", "exact": "perhaps"}


def test_a_string_that_looks_like_json_stays_the_string_the_model_gave() -> None:
    arguments = FishAudioTelephony().tool_arguments({"query": "[1, 2]", "order": "true"}, _declared)

    assert arguments == {"query": "[1, 2]", "order": "true"}


async def test_a_set_is_created_whole_and_held_exactly() -> None:
    vendor = FishAudioVendor()
    telephony = _telephony(vendor)
    bodies = [_tool(), _tool(name="get_tasks_tool")]

    ids = await telephony.create_tools(KEY, bodies)
    held = await telephony.hold_tools(KEY, ids, bodies)

    assert held.ids == tuple(ids) and held.recreated == () and held.rewritten == ()
    # The token is write-only at the vendor: a tool that holds is never rewritten for it.
    assert not [path for method, path, _b in vendor.calls if method == "PATCH"]


async def test_a_tool_edited_on_the_portal_is_rewritten_and_a_lost_one_re_created() -> None:
    vendor = FishAudioVendor()
    telephony = _telephony(vendor)
    bodies = [_tool(), _tool(name="get_tasks_tool")]
    edited, lost = await telephony.create_tools(KEY, bodies)
    vendor.tools[edited]["description"] = "Edited by hand."
    del vendor.tools[lost]

    held = await telephony.hold_tools(KEY, [edited, lost], bodies)

    assert held.rewritten == (edited,)
    assert held.ids[0] == edited and held.ids[1] != lost
    assert held.recreated == (held.ids[1],)
    assert vendor.tools[edited]["description"] == "Reads the calendar."


def test_the_delegation_tool_keeps_the_voice_talking_while_lia_works() -> None:
    body = _tool(name=LIVE_DELEGATION_TOOL_NAME, asynchronous=True, timeout_seconds=90)

    assert body["execution_mode"] == "background"


# -- the post-call event: its signature ----------------------------------------------------------


def _sign(body: bytes, *, secret: str = SECRET, at: int | None = None, version: str = "v1") -> str:
    stamp = int(datetime.now(UTC).timestamp()) if at is None else at
    digest = hmac.new(secret.encode(), f"{stamp}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={stamp},{version}={digest}"


def test_a_signed_event_is_accepted_within_the_replay_window() -> None:
    body = b'{"event":"call.analyzed"}'

    assert verify_signature(body, _sign(body), SECRET, 300) is True
    # A future scheme rides beside v1: what is known is read, the rest ignored.
    assert verify_signature(body, _sign(body) + ",v2=deadbeef", SECRET, 300) is True


@pytest.mark.parametrize(
    "header",
    ["", "t=1", "v1=abc", "t=abc,v1=abc", "garbage", "t=,v1="],
)
def test_a_malformed_signature_is_refused(header: str) -> None:
    assert verify_signature(b"{}", header, SECRET, 300) is False


def test_a_forged_tampered_or_replayed_event_is_refused() -> None:
    body = b'{"event":"call.analyzed"}'
    old = int(datetime.now(UTC).timestamp()) - 3600

    assert verify_signature(body, _sign(body, secret="forged"), SECRET, 300) is False
    assert verify_signature(b'{"event":"evil"}', _sign(body), SECRET, 300) is False
    assert verify_signature(body, _sign(body, at=old), SECRET, 300) is False
    assert verify_signature(body, _sign(body), "", 300) is False


def test_another_vendors_scheme_never_passes_for_this_one() -> None:
    body = b'{"event":"call.analyzed"}'

    assert verify_signature(body, _sign(body, version="v0"), SECRET, 300) is False


# -- the post-call event: the call's record -------------------------------------------------------

CALL_ID = "0b6f8a52-7c1e-4d7b-9a58-2f3c4d5e6f70"


def _session(**overrides: Any) -> dict[str, Any]:
    session: dict[str, Any] = {
        "id": "sess_1",
        "agent_id": "agent0001",
        "source": "phone",
        "status": "completed",
        "direction": "outbound",
        "dial_status": "answered",
        "end_reason": "user_hangup",
        "conversation_started_at": "2026-11-18T12:01:12Z",
        "conversation_ended_at": "2026-11-18T12:04:16Z",
        "duration_seconds": 184,
        "metadata": {"call_id": CALL_ID},
    }
    session.update(overrides)
    return session


def _analyzed(**overrides: Any) -> dict[str, Any]:
    event: dict[str, Any] = {
        "event": "call.analyzed",
        "event_id": "evt_1",
        "session": _session(),
        "analysis": {
            "status": "completed",
            "summary": "The table is booked for Friday.",
            "data": [
                {"name": "agreed", "type": "boolean", "value": True, "rationale": "…"},
                {"name": "proposed_datetime", "type": "text", "value": "2026-11-20T20:00"},
                {"name": "notes", "type": "text", "value": None},
            ],
            "criteria_results": [],
        },
        "items": [
            {
                "type": "message",
                "role": "assistant",
                "content": "Bonjour, j'appelle pour une réservation.",
                "created_at": "2026-11-18T12:01:13Z",
            },
            {
                "type": "message",
                "role": "user",
                "content": "Oui, pour quand ?",
                "created_at": "2026-11-18T12:01:18Z",
            },
            {
                "type": "message",
                "role": "assistant",
                "content": "Vendredi à vingt heures.",
                "created_at": "2026-11-18T12:01:25Z",
            },
        ],
    }
    event.update(overrides)
    return event


def test_an_analyzed_call_becomes_the_record_every_reader_already_reads() -> None:
    record = call_record(_analyzed())

    assert record is not None
    assert extract_call_id(record) == CALL_ID
    assert extract_agent_id(record) == "agent0001"
    assert extract_call_seconds(record) == 184
    assert extract_transcript_summary(record) == "The table is booked for Friday."
    assert map_status(record) is PhoneCallStatus.COMPLETED
    assert callee_spoke(record) is True
    assert extract_transcript_text(record) == (
        "agent: Bonjour, j'appelle pour une réservation.\n"
        "user: Oui, pour quand ?\n"
        "agent: Vendredi à vingt heures."
    )


def test_the_collected_data_is_read_by_the_same_key_as_the_data_contract() -> None:
    record = call_record(_analyzed())
    assert record is not None

    collected = nested(record, "data", "analysis", "data_collection_results")

    # The shape ``StructuredCallData`` and ``SelfCallData`` are validated from;
    # a field the vendor could not fill is absent, never a null to coerce.
    assert collected == {
        "agreed": {"value": True},
        "proposed_datetime": {"value": "2026-11-20T20:00"},
    }


def test_the_turns_keep_their_place_in_the_call() -> None:
    record = call_record(_analyzed())
    assert record is not None

    turns = VoiceTranscript.from_vendor_payload(
        record, delegation_tool=LIVE_DELEGATION_TOOL_NAME
    ).turns

    assert [(turn.role, turn.offset_seconds) for turn in turns] == [
        ("assistant", 1),
        ("user", 6),
        ("assistant", 13),
    ]


def test_an_exchange_in_which_the_voice_delegated_is_marked_whole() -> None:
    items = [
        {"type": "message", "role": "assistant", "content": "Bonjour Alex."},
        {"type": "message", "role": "user", "content": "Envoie un mail à Marie."},
        {
            "type": "tool_call",
            "call_id": "t1",
            "tool_name": LIVE_DELEGATION_TOOL_NAME,
            "input": "{}",
        },
        {
            "type": "tool_result",
            "call_id": "t1",
            "tool_name": LIVE_DELEGATION_TOOL_NAME,
            "status": "completed",
        },
        {"type": "message", "role": "assistant", "content": "C'est envoyé."},
        {"type": "message", "role": "user", "content": "Merci."},
        {"type": "message", "role": "assistant", "content": "Au revoir."},
    ]
    record = call_record(_analyzed(items=items))
    assert record is not None

    turns = VoiceTranscript.from_vendor_payload(
        record, delegation_tool=LIVE_DELEGATION_TOOL_NAME
    ).turns

    # The chat already holds the delegated exchange: only the rest is voice-only.
    assert [(turn.text, turn.delegated) for turn in turns] == [
        ("Bonjour Alex.", False),
        ("Envoie un mail à Marie.", True),
        ("C'est envoyé.", True),
        ("Merci.", False),
        ("Au revoir.", False),
    ]


@pytest.mark.parametrize(
    ("analysis", "items"),
    [
        ({"status": "skipped", "summary": None, "data": [], "criteria_results": []}, []),
        ({"status": "error", "summary": None, "data": [], "error": "x"}, None),
        (None, None),
    ],
)
def test_a_call_nothing_could_be_analysed_of_is_still_a_record(
    analysis: dict[str, Any] | None, items: list[dict[str, Any]] | None
) -> None:
    record = call_record(_analyzed(analysis=analysis, items=items))

    assert record is not None
    assert extract_transcript_summary(record) == ""
    assert extract_transcript_text(record) == ""
    assert callee_spoke(record) is False
    assert nested(record, "data", "analysis", "data_collection_results") == {}
    assert map_status(record) is PhoneCallStatus.COMPLETED


def test_a_session_in_which_no_conversation_took_place_is_a_failed_call() -> None:
    session = _session(status="failed", end_reason="agent_join_timeout", duration_seconds=None)

    record = call_record(_analyzed(session=session, items=[]))

    assert record is not None
    assert map_status(record) is PhoneCallStatus.FAILED
    assert extract_call_seconds(record) is None


@pytest.mark.parametrize(
    ("dial_status", "expected"),
    [
        ("no_answer", PhoneCallStatus.NO_ANSWER),
        # A busy line is a call nobody picked up.
        ("busy", PhoneCallStatus.NO_ANSWER),
        ("failed", PhoneCallStatus.FAILED),
    ],
)
def test_a_dial_nobody_answered_is_the_only_event_of_its_call_and_its_record(
    dial_status: str, expected: PhoneCallStatus
) -> None:
    event = {
        "event": "phone_call.dial_finished",
        "event_id": "evt_2",
        "dial_status": dial_status,
        "answered_by": None,
        "session": _session(status="failed", dial_status=dial_status, duration_seconds=None),
    }

    record = call_record(event)

    assert record is not None
    assert extract_call_id(record) == CALL_ID
    facts = read_call_facts(record)
    assert facts.status is expected
    assert facts.callee_spoke is False
    assert extract_call_seconds(record) is None


@pytest.mark.parametrize(
    "event",
    [
        # The transcript comes with `call.analyzed`: these two report no end to close from.
        {"event": "call.ended", "session": _session(), "ended_reason": "user_hangup"},
        {"event": "phone_call.dial_finished", "dial_status": "answered", "session": _session()},
        {"event": "call.inbound", "call": {"caller_number": "+15551234567"}},
        {"event": "something.new", "session": _session()},
        {"session": _session()},
        {"event": "call.analyzed"},
        {"event": "call.analyzed", "session": "not an object"},
    ],
)
def test_an_event_that_reports_no_calls_end_gives_no_record(event: dict[str, Any]) -> None:
    assert call_record(event) is None


def test_a_record_without_lias_call_id_names_no_call() -> None:
    record = call_record(_analyzed(session=_session(metadata={"order_ref": "SO-1042"})))

    # Another integration's session on the same agent: read, and resolved to nothing.
    assert record is not None
    assert extract_call_id(record) is None
