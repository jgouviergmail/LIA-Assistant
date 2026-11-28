"""A Fish Audio rehearsal runs on an EMPTY agent of LIA's, never on the person's own.

The real client runs on ``httpx.MockTransport`` against the stateful fake of the
Agents API (``tests/helpers/fishaudio_agents_vendor``, measured 2026-11-18): an
agent the API creates is a draft, a session runs the last PUBLISHED version, and
a session's override must be allowed on the agent.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest

from src.core.constants import LIVE_PORTAL_VOICE
from src.domains.live.preferences import LivePreferences
from src.domains.live.providers import (
    IsolatedAgents,
    LiveAgentGone,
    LiveAgentNotReady,
    LiveSetupInputs,
)
from src.domains.live.providers.fishaudio_live import FishAudioLiveProvider
from src.domains.voice.expressive_cues import NO_CUES
from src.infrastructure.llm.providers.fishaudio_agents import (
    FishAudioAgentsClient,
    FishAudioAgentsError,
)
from tests.helpers.fishaudio_agents_vendor import FishAudioVendor, default_config

pytestmark = pytest.mark.unit

PERSON = "p" * 32
KEY = "sk-fish-test"


def _person_config() -> dict[str, Any]:
    """The person's agent: their voice and model, and everything a rehearsal must not reach."""
    config = default_config()
    config["prompt"]["system_prompt"] = "PRIVATE ORDINARY PROMPT"
    config["tools"]["tool_ids"] = ["tool-private"]
    config["webhooks"] = {"post_call": [{"url": "https://private.invalid/hook"}]}
    config["knowledge_base"] = {"enabled": True, "knowledge_source_ids": ["private-source"]}
    config["asr"] = {"model": "deepgram:nova-3", "keyterms": ["PRIVATE NAME"]}
    return config


@pytest.fixture
def vendor() -> FishAudioVendor:
    workspace = FishAudioVendor(api_key=KEY)
    workspace.add_tool({"name": "private", "tool_type": "client"}, tool_id="tool-private")
    workspace.add_agent(PERSON, name="My agent", config=_person_config())
    return workspace


def _provider(vendor: FishAudioVendor) -> FishAudioLiveProvider:
    provider = FishAudioLiveProvider()
    provider._client = lambda api_key: FishAudioAgentsClient(  # type: ignore[method-assign]
        api_key, transport=httpx.MockTransport(vendor)
    )
    return provider


def _rehearsal(model: str) -> LiveSetupInputs:
    return LiveSetupInputs(
        model=model,
        voice=LIVE_PORTAL_VOICE,
        thinking_level=None,
        system_instruction="Play a fictional landlord.",
        tool_declaration=None,
        preferences=LivePreferences(),
        trigger_tokens=25_000,
        target_tokens=8_000,
        audio_transport="webrtc",
        resumable=False,
    )


def test_the_provider_declares_the_capability() -> None:
    assert isinstance(FishAudioLiveProvider(), IsolatedAgents)


async def test_an_empty_agent_is_created_published_opened_and_proven(
    vendor: FishAudioVendor,
) -> None:
    provider = _provider(vendor)
    before = json.dumps(vendor.agents[PERSON], sort_keys=True)

    agent_id = await provider.create_isolated_agent(KEY, PERSON, "LIA rehearsal m", "")

    assert agent_id != PERSON
    # The person's agent is read, never written.
    assert json.dumps(vendor.agents[PERSON], sort_keys=True) == before
    live = vendor.live_config(agent_id)
    assert live["voice"]["voice_id"] == "clara" and live["voice"]["engine"] == "live3"
    assert live["llm"]["model"] == "openai/gpt-6.1-terra-fast"
    for private in ("PRIVATE", "private-", "tool-private"):
        assert private not in json.dumps(live)
    assert live["prompt"]["first_message_mode"] == "off"
    assert live["conversation"]["record_audio"] is False
    assert "system_prompt" in vendor.agents[agent_id]["overrides_allowed"]
    assert await provider.checked_isolated_agent(KEY, agent_id) is NO_CUES


async def test_a_session_on_the_empty_agent_carries_the_rehearsal_words(
    vendor: FishAudioVendor,
) -> None:
    provider = _provider(vendor)
    agent_id = await provider.create_isolated_agent(KEY, PERSON, "LIA rehearsal m", "")
    now = datetime.now(UTC)

    credential = await provider.mint(
        KEY,
        _rehearsal(agent_id),
        expires_at=now + timedelta(minutes=10),
        connect_deadline_at=now + timedelta(seconds=30),
    )

    session = vendor.sessions[json.loads(credential.name)["session_id"]]
    assert session["agent_id"] == agent_id
    assert session["request"]["overrides"] == {"system_prompt": "Play a fictional landlord."}


async def test_an_agent_never_published_is_the_persons_to_publish(
    vendor: FishAudioVendor,
) -> None:
    vendor.add_agent("u" * 32, published=False)

    with pytest.raises(LiveAgentNotReady):
        await _provider(vendor).create_isolated_agent(KEY, "u" * 32, "LIA rehearsal m", "")

    assert vendor.paths("POST") == []


async def test_a_creation_whose_publication_is_refused_leaves_no_agent_behind(
    vendor: FishAudioVendor,
) -> None:
    vendor.refusals[("POST", "/publish")] = 500
    agents_before = set(vendor.agents)

    with pytest.raises(FishAudioAgentsError):
        await _provider(vendor).create_isolated_agent(KEY, PERSON, "LIA rehearsal m", "")

    assert set(vendor.agents) == agents_before
    assert any(path.endswith("/agents/agent0001") for path in vendor.paths("DELETE"))


async def test_a_refresh_publishes_the_persons_new_sound_and_nothing_when_unchanged(
    vendor: FishAudioVendor,
) -> None:
    provider = _provider(vendor)
    agent_id = await provider.create_isolated_agent(KEY, PERSON, "LIA rehearsal m", "")
    versions = len(vendor.agents[agent_id]["versions"])

    await provider.refresh_isolated_agent(KEY, PERSON, agent_id, "")
    assert len(vendor.agents[agent_id]["versions"]) == versions

    vendor.agents[PERSON]["draft"]["voice"]["voice_id"] = "nora"
    vendor._publish(vendor.agents[PERSON], title="the person's own edit")
    await provider.refresh_isolated_agent(KEY, PERSON, agent_id, "")

    assert len(vendor.agents[agent_id]["versions"]) == versions + 1
    assert vendor.live_config(agent_id)["voice"]["voice_id"] == "nora"
    assert await provider.checked_isolated_agent(KEY, agent_id) is NO_CUES


async def test_one_empty_agent_speaks_each_rehearsal_language_in_turn(
    vendor: FishAudioVendor,
) -> None:
    """A language session publishes its language; a Theatre rehearsal after it speaks
    the person's own again. The proof reads the version the agent runs."""
    provider = _provider(vendor)
    before = json.dumps(vendor.agents[PERSON], sort_keys=True)
    agent_id = await provider.create_isolated_agent(
        KEY, PERSON, "LIA rehearsal m", "", language="en"
    )
    assert vendor.live_config(agent_id)["voice"]["speaking_language"] == "en"
    assert await provider.checked_isolated_agent(KEY, agent_id, target="en") is NO_CUES

    await provider.refresh_isolated_agent(KEY, PERSON, agent_id, "")
    assert vendor.live_config(agent_id)["voice"]["speaking_language"] == "fr"
    assert await provider.checked_isolated_agent(KEY, agent_id, target="en") is None

    await provider.refresh_isolated_agent(KEY, PERSON, agent_id, "", language="zh-CN")
    assert vendor.live_config(agent_id)["voice"]["speaking_language"] == "zh"
    assert await provider.checked_isolated_agent(KEY, agent_id, target="zh-CN") is NO_CUES
    # The person's own agent is read, never written.
    assert json.dumps(vendor.agents[PERSON], sort_keys=True) == before


async def test_an_empty_agent_the_portal_changed_is_refused(vendor: FishAudioVendor) -> None:
    provider = _provider(vendor)
    agent_id = await provider.create_isolated_agent(KEY, PERSON, "LIA rehearsal m", "")
    vendor.agents[agent_id]["draft"]["tools"]["tool_ids"] = ["tool-private"]
    vendor._publish(vendor.agents[agent_id], title="edited on the portal")

    assert await provider.checked_isolated_agent(KEY, agent_id) is None


async def test_an_agent_with_no_version_is_not_proven_empty(vendor: FishAudioVendor) -> None:
    vendor.add_agent("d" * 32, published=False)

    assert await _provider(vendor).checked_isolated_agent(KEY, "d" * 32) is None


async def test_an_empty_agent_the_workspace_no_longer_holds_is_said_gone(
    vendor: FishAudioVendor,
) -> None:
    """Deleted on the portal: neither « changed » nor a vendor failure (production, 2026-11-18)."""
    provider = _provider(vendor)
    agent_id = await provider.create_isolated_agent(KEY, PERSON, "LIA rehearsal m", "")
    del vendor.agents[agent_id]

    with pytest.raises(LiveAgentGone):
        await provider.checked_isolated_agent(KEY, agent_id)


async def test_a_vendor_failure_on_the_empty_agent_is_not_read_as_gone(
    vendor: FishAudioVendor,
) -> None:
    """Only the vendor saying the AGENT does not exist is « gone »: a failure stays a failure."""
    provider = _provider(vendor)
    agent_id = await provider.create_isolated_agent(KEY, PERSON, "LIA rehearsal m", "")
    vendor.refusals[("GET", "/versions")] = 500

    with pytest.raises(FishAudioAgentsError):
        await provider.checked_isolated_agent(KEY, agent_id)

    # A 404 the agent's own entity does not confirm is no proof either.
    vendor.refusals[("GET", "/versions")] = 404
    with pytest.raises(FishAudioAgentsError):
        await provider.checked_isolated_agent(KEY, agent_id)
    assert agent_id in vendor.agents


async def test_the_persons_own_agent_missing_is_never_read_as_the_empty_one_gone(
    vendor: FishAudioVendor,
) -> None:
    """The person's agent is theirs: its absence is the vendor's refusal, not a reason to build."""
    provider = _provider(vendor)
    agent_id = await provider.create_isolated_agent(KEY, PERSON, "LIA rehearsal m", "")
    del vendor.agents[PERSON]

    with pytest.raises(FishAudioAgentsError):
        await provider.refresh_isolated_agent(KEY, PERSON, agent_id, "")
    with pytest.raises(FishAudioAgentsError):
        await provider.create_isolated_agent(KEY, PERSON, "LIA rehearsal n", "")


DESCRIPTION = "An empty agent LIA keeps for voice rehearsals."


async def test_the_empty_agent_says_on_the_portal_what_it_is(vendor: FishAudioVendor) -> None:
    """The person found a second agent on their workspace and nothing said what it was."""
    provider = _provider(vendor)

    agent_id = await provider.create_isolated_agent(KEY, PERSON, "LIA rehearsal m", DESCRIPTION)

    assert vendor.agents[agent_id]["description"] == DESCRIPTION
    assert await provider.checked_isolated_agent(KEY, agent_id) is NO_CUES


async def test_a_refresh_writes_the_description_an_older_agent_lacks_then_nothing(
    vendor: FishAudioVendor,
) -> None:
    """An agent built before the description existed receives it once, never again."""
    provider = _provider(vendor)
    agent_id = await provider.create_isolated_agent(KEY, PERSON, "LIA rehearsal m", DESCRIPTION)
    vendor.agents[agent_id]["description"] = ""

    await provider.refresh_isolated_agent(KEY, PERSON, agent_id, DESCRIPTION)
    assert vendor.agents[agent_id]["description"] == DESCRIPTION

    written = len(vendor.paths("PATCH"))
    await provider.refresh_isolated_agent(KEY, PERSON, agent_id, DESCRIPTION)
    assert len(vendor.paths("PATCH")) == written
    # The person's own agent is never described by LIA.
    assert vendor.agents[PERSON]["description"] == ""
