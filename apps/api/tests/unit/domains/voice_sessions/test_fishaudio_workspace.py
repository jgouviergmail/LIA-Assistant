"""LIA's tools and published configuration on a Fish Audio agent — without the network.

The real client runs on ``httpx.MockTransport`` against the stateful fake of
the Agents API (``tests/helpers/fishaudio_agents_vendor``, measured 2026-11-18).
What is asserted is what the WORKSPACE holds afterwards and which calls it was
sent: a start that writes nothing it did not have to, never publishes what the
person did not decide to publish, and leaves no orphan behind a refusal.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from src.core.constants import FISHAUDIO_AGENT_VERSION_TITLE
from src.domains.voice_sessions.fishaudio_workspace import (
    FishAudioAgentNotReady,
    grant_overrides,
    hold_set,
    publish_requirements,
    read_published,
    release_left,
    require_settled_draft,
    session_requirements,
)
from src.infrastructure.llm.providers.fishaudio_agents import FishAudioAgentsClient
from src.infrastructure.observability.metrics_live import live_agent_tools_repaired_total
from tests.helpers.fishaudio_agents_vendor import FishAudioVendor

pytestmark = pytest.mark.unit

AGENT = "a" * 32
LIA_NAMES = frozenset({"send_to_lia", "get_events_tool"})


def _tool(name: str, **extra: Any) -> dict[str, Any]:
    return {
        "name": name,
        "description": f"What {name} does.",
        "tool_type": "client",
        "parameters": {"type": "object", "properties": {}, "required": []},
        "expects_response": True,
        "timeout_seconds": 20,
        **extra,
    }


BODIES = [_tool("get_events_tool"), _tool("search_emails_tool")]


def _client(vendor: FishAudioVendor) -> FishAudioAgentsClient:
    return FishAudioAgentsClient(vendor.api_key, transport=httpx.MockTransport(vendor))


def _repaired(reason: str) -> float:
    return live_agent_tools_repaired_total.labels(surface="live", reason=reason)._value.get()


def _writes(vendor: FishAudioVendor) -> list[tuple[str, str]]:
    return [(method, path) for method, path, _body in vendor.calls if method != "GET"]


async def _publish(client: FishAudioAgentsClient, requirements: Any) -> list[str]:
    """Read the live version, publish what it lacks; the tool ids it carried before."""
    published = await read_published(client, AGENT)
    await publish_requirements(client, AGENT, published, requirements)
    return published.tool_ids


# -- the set -------------------------------------------------------------------------


async def test_a_set_never_recorded_is_created_whole() -> None:
    vendor = FishAudioVendor()

    held = await hold_set(_client(vendor), None, BODIES, surface="live")

    assert held.created == held.ids
    assert [vendor.tools[tool_id]["name"] for tool_id in held.ids] == [
        "get_events_tool",
        "search_emails_tool",
    ]


async def test_a_recorded_set_the_workspace_holds_is_written_nothing() -> None:
    vendor = FishAudioVendor()
    recorded = [vendor.add_tool(body) for body in BODIES]

    held = await hold_set(_client(vendor), recorded, BODIES, surface="live")

    assert (held.ids, held.created) == (recorded, [])
    assert _writes(vendor) == []


async def test_a_tool_edited_on_the_portal_is_rewritten_under_its_id() -> None:
    vendor = FishAudioVendor()
    recorded = [vendor.add_tool(body) for body in BODIES]
    vendor.tools[recorded[1]]["description"] = "Edited by hand."
    before = _repaired("drifted")

    held = await hold_set(_client(vendor), recorded, BODIES, surface="live")

    assert held.ids == recorded
    assert vendor.tools[recorded[1]]["description"] == BODIES[1]["description"]
    assert _writes(vendor) == [("PATCH", f"/v1/agent/tools/{recorded[1]}")]
    assert _repaired("drifted") == before + 1


async def test_a_tool_the_workspace_lost_is_re_created_in_its_position() -> None:
    vendor = FishAudioVendor()
    recorded = [vendor.add_tool(body) for body in BODIES]
    del vendor.tools[recorded[0]]
    before = _repaired("lost")

    held = await hold_set(_client(vendor), recorded, BODIES, surface="live")

    assert held.ids[1] == recorded[1]
    assert held.created == [held.ids[0]]
    assert vendor.tools[held.ids[0]]["name"] == "get_events_tool"
    assert _repaired("lost") == before + 1


async def test_a_set_recorded_under_another_shape_is_created_whole() -> None:
    vendor = FishAudioVendor()
    recorded = [vendor.add_tool(BODIES[0])]

    held = await hold_set(_client(vendor), recorded, BODIES, surface="live")

    assert len(held.ids) == 2
    assert recorded[0] not in held.ids
    assert held.created == held.ids


async def test_a_workspace_that_cannot_be_read_refuses_the_set() -> None:
    vendor = FishAudioVendor()
    recorded = [vendor.add_tool(body) for body in BODIES]
    vendor.transport_failures[("GET", f"/tools/{recorded[0]}")] = httpx.ReadTimeout

    with pytest.raises(httpx.ReadTimeout):
        await hold_set(_client(vendor), recorded, BODIES, surface="live")

    assert _writes(vendor) == []


# -- the published configuration -----------------------------------------------------


async def test_a_live_version_that_holds_what_lia_needs_is_left_alone() -> None:
    vendor = FishAudioVendor()
    tool_id = vendor.add_tool(BODIES[0])
    config = _config(tool_ids=[tool_id], first_message_mode="off")
    vendor.add_agent(AGENT, config=config)

    carried = await _publish(
        _client(vendor), session_requirements([tool_id], first_message_mode="off")
    )

    assert carried == [tool_id]
    assert _writes(vendor) == []
    # The draft is not even read: nothing needs it.
    assert f"/v1/agent/agents/{AGENT}/config" not in vendor.paths("GET")


async def test_an_opening_left_to_the_portal_is_never_rewritten() -> None:
    # Owner decision 2026-12-17: a live session opens as the person set it there.
    vendor = FishAudioVendor()
    tool_id = vendor.add_tool(BODIES[0])
    vendor.add_agent(AGENT, config=_config(tool_ids=[tool_id], first_message_mode="prompt"))

    await _publish(_client(vendor), session_requirements([tool_id], first_message_mode=None))

    assert _writes(vendor) == []
    assert vendor.live_config(AGENT)["prompt"]["first_message_mode"] == "prompt"


async def test_what_the_live_version_lacks_is_published_in_one_call() -> None:
    vendor = FishAudioVendor()
    theirs = vendor.add_tool(_tool("book_a_table"))
    tool_id = vendor.add_tool(BODIES[0])
    vendor.add_agent(AGENT, config=_config(tool_ids=[theirs], first_message_mode="prompt"))

    carried = await _publish(
        _client(vendor), session_requirements([tool_id], first_message_mode="off")
    )

    live = vendor.live_config(AGENT)
    assert carried == [theirs]
    assert live["tools"] == {**live["tools"], "enabled": True, "tool_ids": [tool_id]}
    assert live["prompt"]["first_message_mode"] == "off"
    assert _writes(vendor) == [("POST", f"/v1/agent/agents/{AGENT}/publish")]
    assert vendor.agents[AGENT]["versions"][-1]["version_title"] == FISHAUDIO_AGENT_VERSION_TITLE
    # Nothing else of the person's configuration moved.
    assert live["voice"] == _config(tool_ids=[], first_message_mode="prompt")["voice"]


async def test_an_agent_never_published_is_not_published_by_lia() -> None:
    vendor = FishAudioVendor()
    vendor.add_agent(AGENT, published=False)

    with pytest.raises(FishAudioAgentNotReady) as refusal:
        await _publish(_client(vendor), session_requirements([], first_message_mode="off"))

    assert refusal.value.reason == "unpublished"
    assert _writes(vendor) == []


async def test_the_persons_unpublished_changes_are_never_published_for_them() -> None:
    vendor = FishAudioVendor()
    tool_id = vendor.add_tool(BODIES[0])
    vendor.add_agent(AGENT)
    # The person changed the voice on the portal and did not publish.
    vendor.agents[AGENT]["draft"]["voice"]["voice_id"] = "nora"

    with pytest.raises(FishAudioAgentNotReady) as refusal:
        await _publish(_client(vendor), session_requirements([tool_id], first_message_mode="off"))

    assert refusal.value.reason == "draft_pending"
    assert _writes(vendor) == []
    assert vendor.live_config(AGENT)["voice"]["voice_id"] == "clara"


async def test_pending_changes_do_not_refuse_a_start_that_publishes_nothing() -> None:
    vendor = FishAudioVendor()
    tool_id = vendor.add_tool(BODIES[0])
    vendor.add_agent(AGENT, config=_config(tool_ids=[tool_id], first_message_mode="off"))
    vendor.agents[AGENT]["draft"]["voice"]["voice_id"] = "nora"

    carried = await _publish(
        _client(vendor), session_requirements([tool_id], first_message_mode="off")
    )

    assert carried == [tool_id]
    assert _writes(vendor) == []


async def test_a_draft_that_moves_while_lia_publishes_is_refused_not_overwritten() -> None:
    vendor = FishAudioVendor()
    tool_id = vendor.add_tool(BODIES[0])
    vendor.add_agent(AGENT)

    def _racing(request: httpx.Request) -> httpx.Response:
        answer = vendor(request)
        if request.method == "GET" and request.url.path.endswith("/config"):
            # The person saves an edit right after LIA read the draft.
            vendor.agents[AGENT]["draft"]["voice"]["voice_id"] = "nora"
        return answer

    client = FishAudioAgentsClient(vendor.api_key, transport=httpx.MockTransport(_racing))

    with pytest.raises(FishAudioAgentNotReady) as refusal:
        await _publish(client, session_requirements([tool_id], first_message_mode="off"))

    assert refusal.value.reason == "draft_pending"
    assert len(vendor.agents[AGENT]["versions"]) == 1


async def test_a_pending_draft_is_refused_before_a_set_is_created_for_nothing() -> None:
    vendor = FishAudioVendor()
    vendor.add_agent(AGENT)
    vendor.agents[AGENT]["draft"]["voice"]["voice_id"] = "nora"
    client = _client(vendor)

    with pytest.raises(FishAudioAgentNotReady) as refusal:
        await require_settled_draft(client, AGENT, await read_published(client, AGENT))

    assert refusal.value.reason == "draft_pending"


async def test_a_settled_draft_lets_the_set_be_created() -> None:
    vendor = FishAudioVendor()
    vendor.add_agent(AGENT)
    client = _client(vendor)

    await require_settled_draft(client, AGENT, await read_published(client, AGENT))

    assert _writes(vendor) == []


# -- the permissions -----------------------------------------------------------------


async def test_a_missing_permission_is_added_to_the_persons_own() -> None:
    vendor = FishAudioVendor()
    vendor.add_agent(AGENT, overrides_allowed=["language"])
    client = _client(vendor)

    await grant_overrides(client, AGENT, await client.get_agent(AGENT), ("system_prompt",))

    assert vendor.agents[AGENT]["overrides_allowed"] == ["language", "system_prompt"]


async def test_a_permission_already_held_costs_no_write() -> None:
    vendor = FishAudioVendor()
    vendor.add_agent(AGENT)
    client = _client(vendor)

    await grant_overrides(client, AGENT, await client.get_agent(AGENT), ("system_prompt",))

    assert _writes(vendor) == []


# -- the sweep -----------------------------------------------------------------------


async def test_what_lia_left_is_released_and_the_persons_tools_are_kept() -> None:
    vendor = FishAudioVendor()
    theirs = vendor.add_tool(_tool("book_a_table"))
    retired = vendor.add_tool(_tool("renamed_since"))
    orphan = vendor.add_tool(_tool("send_to_lia"))
    shared = vendor.add_tool(_tool("get_events_tool"))
    vendor.add_agent("b" * 32, config=_config(tool_ids=[shared], first_message_mode="off"))

    outcomes = await release_left(
        _client(vendor),
        [theirs, retired, orphan, shared, "0" * 32],
        recorded={retired},
        lia_names=LIA_NAMES,
    )

    assert sorted(outcomes) == ["freed", "freed", "in_use"]
    assert set(vendor.tools) == {theirs, shared}


async def test_a_sweep_the_workspace_refuses_to_read_releases_nothing() -> None:
    vendor = FishAudioVendor()
    orphan = vendor.add_tool(_tool("send_to_lia"))
    vendor.transport_failures[("GET", f"/tools/{orphan}")] = httpx.ConnectError

    outcomes = await release_left(_client(vendor), [orphan], recorded=set(), lia_names=LIA_NAMES)

    assert outcomes == []
    assert orphan in vendor.tools


def _config(*, tool_ids: list[str], first_message_mode: str) -> dict[str, Any]:
    from tests.helpers.fishaudio_agents_vendor import default_config

    config = default_config()
    config["tools"]["tool_ids"] = list(tool_ids)
    config["prompt"]["first_message_mode"] = first_message_mode
    return config
