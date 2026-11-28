"""The Fish Audio Agents client — without the network.

Run on ``httpx.MockTransport`` against a stateful fake that reproduces what the
real API answered on 2026-11-18 (``tests/helpers/fishaudio_agents_vendor``): the
client is the real one, and what a test asserts is what the vendor was sent and
what the caller is handed back.
"""

from __future__ import annotations

import httpx
import pytest

from src.core.constants import FISHAUDIO_AGENTS_LIST_MAX_PAGES
from src.infrastructure.llm.providers.fishaudio_agents import (
    FishAudioAgentsClient,
    FishAudioAgentsError,
)
from tests.helpers.fishaudio_agents_vendor import FishAudioVendor

pytestmark = pytest.mark.unit

KEY = "sk-fish-test"
AGENT = "a" * 32
CLIENT_TOOL = {
    "name": "send_to_lia",
    "description": "Hand the request to LIA.",
    "tool_type": "client",
    "parameters": {"type": "object", "properties": {}, "required": []},
    "expects_response": True,
    "timeout_seconds": 90,
}


def _client(vendor: FishAudioVendor, *, key: str = KEY) -> FishAudioAgentsClient:
    return FishAudioAgentsClient(key, transport=httpx.MockTransport(vendor))


# -- authentication and refusals -----------------------------------------------------


async def test_a_key_the_vendor_refuses_is_an_authentication_failure() -> None:
    vendor = FishAudioVendor()

    with pytest.raises(FishAudioAgentsError) as refusal:
        await _client(vendor, key="sk-wrong").list_agents()

    assert refusal.value.status_code == 401
    assert refusal.value.is_auth_error


async def test_a_refusal_carries_the_vendors_reason_code_never_its_words() -> None:
    vendor = FishAudioVendor()
    vendor.add_agent(AGENT)

    with pytest.raises(FishAudioAgentsError) as refusal:
        await _client(vendor).publish(
            AGENT, config={}, expected_config_hash="sha256:stale", title="LIA"
        )

    assert (refusal.value.status_code, refusal.value.reason) == (409, "draft_changed")
    assert "expected_config_hash" not in str(refusal.value)


async def test_a_validation_refusal_answered_as_a_list_reads_as_a_refusal_with_no_reason() -> None:
    vendor = FishAudioVendor()

    with pytest.raises(FishAudioAgentsError) as refusal:
        await _client(vendor).create_tool({**CLIENT_TOOL, "timeout_seconds": 200})

    assert (refusal.value.status_code, refusal.value.reason) == (422, None)


async def test_a_request_that_got_no_answer_keeps_its_transport_category() -> None:
    vendor = FishAudioVendor()
    vendor.transport_failures[("POST", "/sessions")] = httpx.ReadTimeout

    with pytest.raises(httpx.ReadTimeout) as lost:
        await _client(vendor).create_session({"agent_id": AGENT})

    # The neutral words carry no key and no vendor prose.
    assert KEY not in str(lost.value)


# -- agents --------------------------------------------------------------------------


async def test_the_agents_are_read_page_after_page() -> None:
    vendor = FishAudioVendor()
    vendor.page_size_cap = 2
    for index in range(5):
        vendor.add_agent(f"{index:032d}", name=f"Agent {index}")
    vendor.add_agent("f" * 32, name="Archived", status="archived")

    agents = await _client(vendor).list_agents()

    assert [agent["name"] for agent in agents] == [f"Agent {index}" for index in range(5)]


async def test_a_listing_that_never_ends_is_bounded() -> None:
    vendor = FishAudioVendor()
    vendor.page_size_cap = 1
    for index in range(FISHAUDIO_AGENTS_LIST_MAX_PAGES + 3):
        vendor.add_agent(f"{index:032d}")

    agents = await _client(vendor).list_agents()

    assert len(agents) == FISHAUDIO_AGENTS_LIST_MAX_PAGES


async def test_the_live_version_is_the_newest_and_a_draft_only_agent_has_none() -> None:
    vendor = FishAudioVendor()
    vendor.add_agent(AGENT)
    vendor.add_agent("b" * 32, published=False)
    client = _client(vendor)
    await client.publish(AGENT, config={"prompt": {"first_message_mode": "off"}}, title="LIA")

    live = await client.live_version(AGENT)

    assert live is not None
    assert live["version_number"] == 2
    assert live["config"]["prompt"]["first_message_mode"] == "off"
    assert await client.live_version("b" * 32) is None


async def test_a_publication_patches_the_draft_and_publishes_it_in_one_call() -> None:
    vendor = FishAudioVendor()
    vendor.add_agent(AGENT)
    tool_id = vendor.add_tool(CLIENT_TOOL)
    client = _client(vendor)
    draft = await client.get_draft_config(AGENT)

    published = await client.publish(
        AGENT,
        config={"tools": {"tool_ids": [tool_id]}},
        expected_config_hash=draft["config_hash"],
        title="LIA",
    )

    assert published["created"] is True
    assert vendor.live_config(AGENT)["tools"]["tool_ids"] == [tool_id]
    assert vendor.paths("POST") == [f"/v1/agent/agents/{AGENT}/publish"]
    assert vendor.agents[AGENT]["versions"][-1]["version_title"] == "LIA"


async def test_the_allowed_overrides_are_replaced_at_once() -> None:
    vendor = FishAudioVendor()
    vendor.add_agent(AGENT, overrides_allowed=["language"])

    await _client(vendor).set_overrides_allowed(AGENT, ["language", "system_prompt"])

    assert vendor.agents[AGENT]["overrides_allowed"] == ["language", "system_prompt"]
    assert len(vendor.agents[AGENT]["versions"]) == 1


# -- tools ---------------------------------------------------------------------------


async def test_a_tool_is_created_and_read_back_whole() -> None:
    vendor = FishAudioVendor()
    client = _client(vendor)

    tool_id = await client.create_tool(CLIENT_TOOL)
    served = await client.get_tool(tool_id)

    assert served is not None
    assert served["parameters"] == CLIENT_TOOL["parameters"]
    assert await client.get_tool("0" * 32) is None


async def test_a_creation_the_vendor_answers_without_an_id_is_a_failure_of_the_vendor() -> None:
    # Raised as the vendor's own failure, so a set being created is rolled back.
    def _nameless(request: httpx.Request) -> httpx.Response:
        return httpx.Response(201, json={"name": "send_to_lia"})

    client = FishAudioAgentsClient(KEY, transport=httpx.MockTransport(_nameless))

    with pytest.raises(FishAudioAgentsError) as refusal:
        await client.create_tool(CLIENT_TOOL)

    assert refusal.value.reason == "invalid_response"


async def test_a_rewrite_never_sends_the_kind_the_vendor_refuses_to_change() -> None:
    vendor = FishAudioVendor()
    client = _client(vendor)
    tool_id = await client.create_tool(CLIENT_TOOL)

    await client.update_tool(tool_id, {**CLIENT_TOOL, "description": "Rewritten."})

    assert vendor.tools[tool_id]["description"] == "Rewritten."
    _method, _path, sent = vendor.calls[-1]
    assert "tool_type" not in sent


async def test_a_release_says_what_became_of_the_tool() -> None:
    vendor = FishAudioVendor()
    vendor.add_agent(AGENT)
    client = _client(vendor)
    used = await client.create_tool(CLIENT_TOOL)
    free = await client.create_tool(CLIENT_TOOL)
    await client.publish(AGENT, config={"tools": {"tool_ids": [used]}}, title="LIA")
    vendor.transport_failures[("DELETE", "/tools/lost")] = httpx.ConnectError

    assert await client.release_tool(free) == "freed"
    assert await client.release_tool(used) == "in_use"
    assert await client.release_tool("0" * 32) == "refused"
    assert await client.release_tool("lost") == "refused"
    assert set(vendor.tools) == {used}


async def test_a_best_effort_delete_never_raises() -> None:
    vendor = FishAudioVendor()
    vendor.transport_failures[("DELETE", "/tools/lost")] = httpx.ConnectError
    client = _client(vendor)

    await client.delete_tool("0" * 32)
    await client.delete_tool("lost")


# -- sessions ------------------------------------------------------------------------


async def test_a_session_is_created_on_the_published_agent_and_ended() -> None:
    vendor = FishAudioVendor()
    vendor.add_agent(AGENT)
    client = _client(vendor)

    token = await client.create_session(
        {"agent_id": AGENT, "overrides": {"system_prompt": "You are LIA's voice."}}
    )
    await client.end_session(token["session_id"])
    record = await client.get_session(token["session_id"])

    assert token["transport"] == "livekit"
    assert record["status"] == "failed"  # never joined: the vendor files it cancelled


async def test_ending_a_session_the_vendor_no_longer_holds_is_not_a_failure() -> None:
    vendor = FishAudioVendor()

    await _client(vendor).end_session("sess_gone")


# -- telephony: the key, the agent LIA provisions, the numbers, the dial ---------------


async def test_a_key_is_checked_on_one_row_of_the_agents_listing() -> None:
    vendor = FishAudioVendor()
    for index in range(5):
        vendor.add_agent(f"{index:032d}")

    assert await _client(vendor).authenticates() is True
    assert await _client(vendor, key="sk-wrong").authenticates() is False
    # One row is asked for: validating a key never pages a workspace.
    assert [body for _m, path, body in vendor.calls if path.endswith("/agents")] == [None, None]


async def test_a_failure_that_is_no_authentication_verdict_is_not_read_as_a_wrong_key() -> None:
    vendor = FishAudioVendor()
    vendor.refusals[("GET", "/agents")] = 503

    with pytest.raises(FishAudioAgentsError) as refusal:
        await _client(vendor).authenticates()

    assert refusal.value.status_code == 503


async def test_an_agent_is_created_as_a_draft_carrying_lias_configuration() -> None:
    vendor = FishAudioVendor()

    agent_id = await _client(vendor).create_agent(
        "LIA telephony — Alex", {"prompt": {"system_prompt": "RULES"}}
    )

    agent = vendor.agents[agent_id]
    assert agent["name"] == "LIA telephony — Alex"
    assert agent["draft"]["prompt"]["system_prompt"] == "RULES"
    # Nothing runs a draft: the caller publishes it before a call.
    assert agent["versions"] == []


async def test_a_creation_the_vendor_answers_without_an_agent_id_is_a_failure() -> None:
    def _nameless(request: httpx.Request) -> httpx.Response:
        return httpx.Response(201, json={"name": "LIA"})

    client = FishAudioAgentsClient(KEY, transport=httpx.MockTransport(_nameless))

    with pytest.raises(FishAudioAgentsError) as refusal:
        await client.create_agent("LIA", {})

    assert refusal.value.reason == "invalid_response"


async def test_deleting_an_agent_is_best_effort_and_never_raises() -> None:
    vendor = FishAudioVendor()
    vendor.add_agent(AGENT)
    client = _client(vendor)

    await client.delete_agent(AGENT)
    assert AGENT not in vendor.agents
    # Gone already, refused, or unreachable: a cleanup never fails its caller.
    await client.delete_agent(AGENT)
    vendor.add_agent(AGENT)
    vendor.refusals[("DELETE", f"/agents/{AGENT}")] = 500
    await client.delete_agent(AGENT)
    vendor.transport_failures[("DELETE", f"/agents/{AGENT}")] = httpx.ConnectError
    await client.delete_agent(AGENT)


async def test_the_workspaces_numbers_are_read_page_after_page() -> None:
    vendor = FishAudioVendor()
    vendor.page_size_cap = 2
    for index in range(5):
        vendor.add_phone_number(f"pn_{index}", f"+1415555010{index}")

    numbers = await _client(vendor).list_phone_numbers()

    assert [row["phone_number_id"] for row in numbers] == [f"pn_{index}" for index in range(5)]


def _dial(**overrides: object) -> dict[str, object]:
    body: dict[str, object] = {
        "agent_id": AGENT,
        "phone_number_id": "pn_1",
        "to_number": "+14155550123",
        "dynamic_variables": {"call_id": "c-1"},
        "metadata": {"call_id": "c-1"},
    }
    body.update(overrides)
    return body


async def test_a_dial_is_queued_under_its_idempotency_key_and_names_its_session() -> None:
    vendor = FishAudioVendor()
    vendor.add_agent(AGENT)
    vendor.add_phone_number("pn_1", "+14155550100")
    client = _client(vendor)

    first = await client.create_phone_call(_dial(), idempotency_key="c-1")
    again = await client.create_phone_call(_dial(), idempotency_key="c-1")

    assert first == again
    assert first.startswith("sess_")
    # The same key and the same body is the same call: one session, not two.
    assert len(vendor.sessions) == 1
    assert vendor.sessions[first]["request"]["to_number"] == "+14155550123"


@pytest.mark.parametrize(
    ("arrange", "status", "reason"),
    [
        ("no_number", 404, "number_not_found"),
        ("unpublished", 409, "agent_not_published"),
        ("no_outbound", 422, "number_termination_missing"),
    ],
)
async def test_a_refused_dial_carries_its_status_and_the_vendors_reason(
    arrange: str, status: int, reason: str
) -> None:
    vendor = FishAudioVendor()
    vendor.add_agent(AGENT, published=arrange != "unpublished")
    if arrange != "no_number":
        vendor.add_phone_number("pn_1", "+14155550100", supports_outbound=arrange != "no_outbound")

    with pytest.raises(FishAudioAgentsError) as refusal:
        await _client(vendor).create_phone_call(_dial(), idempotency_key="c-1")

    assert (refusal.value.status_code, refusal.value.reason) == (status, reason)
    assert vendor.sessions == {}


async def test_a_dial_accepted_without_a_session_is_a_call_placed_never_a_refusal() -> None:
    """The vendor ACCEPTED the dial: a phone may be ringing. An answer that names
    no session is an accepted call nobody can probe — read as a refusal, the
    person would be told to try again, and a second call would ring the same phone."""

    def _queued(request: httpx.Request) -> httpx.Response:
        return httpx.Response(201, json={"status": "queued"})

    client = FishAudioAgentsClient(KEY, transport=httpx.MockTransport(_queued))

    assert await client.create_phone_call(_dial(), idempotency_key="c-1") is None
