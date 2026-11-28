"""An ElevenLabs rehearsal agent the workspace no longer holds is said gone, never failed.

The real client runs on ``httpx.MockTransport``. The vendor's 404 on a resource
it does not hold is its documented answer (seen in production on a call placed
for an agent that had been removed); it is simulated here, never called.
"""

from __future__ import annotations

import json
from copy import deepcopy
from typing import Any

import httpx
import pytest

from src.domains.live.providers import LiveAgentGone, elevenlabs_isolated
from src.domains.telephony.client import ElevenLabsAgentsClient, ElevenLabsAgentsError

pytestmark = pytest.mark.unit


def _client(status: int) -> ElevenLabsAgentsClient:
    """A workspace answering every request with ``status``."""

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"detail": {"status": "refused by the test"}})

    return ElevenLabsAgentsClient("inert-key", transport=httpx.MockTransport(answer))


async def test_an_empty_agent_the_workspace_no_longer_holds_is_said_gone() -> None:
    """Deleted on the portal: neither « changed » nor a vendor failure."""
    with pytest.raises(LiveAgentGone):
        await elevenlabs_isolated.checked_isolated_agent(_client(404), "agent_private")


def _workspace(agents: dict[str, dict[str, Any]]) -> ElevenLabsAgentsClient:
    """A workspace holding ``agents``: reads, creations and patches (merged) on that state."""

    def answer(request: httpx.Request) -> httpx.Response:
        agent_id = request.url.path.rsplit("/", 1)[-1]
        if request.url.path.endswith("/agents/create"):
            agent_id = f"agent_private_{len(agents)}"
            agents[agent_id] = json.loads(request.content)
            return httpx.Response(200, json={"agent_id": agent_id})
        if agent_id not in agents:
            return httpx.Response(404, json={"detail": {"status": "not_found"}})
        if request.method == "PATCH":
            _merge(agents[agent_id], json.loads(request.content))
        return httpx.Response(200, json=agents[agent_id])

    return ElevenLabsAgentsClient("inert-key", transport=httpx.MockTransport(answer))


def _merge(target: dict[str, Any], patch: dict[str, Any]) -> None:
    """A PATCH as the vendor applies it: objects merged, any other value replaced."""
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _merge(target[key], value)
        else:
            target[key] = deepcopy(value)


def _language_of(agent: dict[str, Any]) -> object:
    return agent["conversation_config"]["agent"].get("language")


async def test_one_empty_agent_speaks_each_rehearsal_language_in_turn() -> None:
    """Production 2026-11-20: the empty agent copied the person's French and every English
    session was refused. It now speaks the session's language, then the person's again."""
    person = {
        "conversation_config": {
            "agent": {"language": "fr", "prompt": {"prompt": "PRIVATE", "llm": "fixture"}},
            "tts": {"voice_id": "fixture-voice", "model_id": "eleven_v4_turbo"},
        }
    }
    agents: dict[str, dict[str, Any]] = {"agent_person": deepcopy(person)}
    client = _workspace(agents)

    agent_id = await elevenlabs_isolated.create_isolated_agent(
        client, "agent_person", "LIA rehearsal m", language="en"
    )
    assert _language_of(agents[agent_id]) == "en"
    proven = await elevenlabs_isolated.checked_isolated_agent(client, agent_id, target="en")
    assert proven is not None

    await elevenlabs_isolated.refresh_isolated_agent(client, "agent_person", agent_id)
    assert _language_of(agents[agent_id]) == "fr"
    assert await elevenlabs_isolated.checked_isolated_agent(client, agent_id, target="en") is None

    await elevenlabs_isolated.refresh_isolated_agent(
        client, "agent_person", agent_id, language="zh-CN"
    )
    assert _language_of(agents[agent_id]) == "zh"
    proven = await elevenlabs_isolated.checked_isolated_agent(client, agent_id, target="zh-CN")
    assert proven is not None
    assert agents["agent_person"] == person


@pytest.mark.parametrize("status", [401, 429, 500])
async def test_a_vendor_refusal_that_is_not_an_absence_stays_a_refusal(status: int) -> None:
    """Only the vendor saying the agent does not exist is « gone »."""
    with pytest.raises(ElevenLabsAgentsError) as refusal:
        await elevenlabs_isolated.checked_isolated_agent(_client(status), "agent_private")
    assert refusal.value.status_code == status
