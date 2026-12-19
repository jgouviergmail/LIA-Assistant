"""Fish Audio Agents as a live provider (ADR-393) — without the network.

The person's own agent stands where a model stands. LIA overrides the prompt
per session, and puts its client tools and a silent opening on the version the
agent RUNS — published once, only when that version lacks them, never over the
person's own unpublished edits. The HTTP side runs the real client on
``httpx.MockTransport`` against the stateful fake of the Agents API
(``tests/helpers/fishaudio_agents_vendor``, measured 2026-11-18).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest

from src.core.config import settings
from src.core.constants import (
    FISHAUDIO_AGENT_BLOCKING_TOOL_TIMEOUT_MAX_SECONDS,
    FISHAUDIO_AGENT_TOOL_WAIT_MARGIN_SECONDS,
    FISHAUDIO_AGENTS_LIVEKIT_HOST,
    FISHAUDIO_LIVE_TOOL_KINDS_METADATA_KEY,
    FISHAUDIO_LIVE_TOOL_STAMPS_METADATA_KEY,
    FISHAUDIO_LIVE_TOOLS_FULL_READ_AT_METADATA_KEY,
    FISHAUDIO_LIVE_TOOLS_METADATA_KEY,
    LIVE_PORTAL_VOICE,
)
from src.domains.connectors.models import ConnectorType
from src.domains.live.preferences import LivePreferences
from src.domains.live.providers import PROVIDERS, AgentSyncing, VendorBilling, provider_by_id
from src.domains.live.providers.fishaudio_live import (
    FishAudioLiveProvider,
    client_tool_body,
    set_bodies,
    unserved_token,
)
from src.domains.live.providers.protocol import (
    LiveAgentNotReady,
    LiveSetupInputs,
    served_audio_transport,
)
from src.domains.voice.expressive_cues import NO_CUES
from src.infrastructure.llm.providers.fishaudio_agents import (
    FishAudioAgentsClient,
    FishAudioAgentsError,
)
from src.infrastructure.observability.metrics_live import live_agent_tools_swept_total
from tests.helpers.fishaudio_agents_vendor import FishAudioVendor, default_config

pytestmark = pytest.mark.unit

AGENT = "a" * 32
KEY = "sk-fish-test"
DELEGATION = {
    "name": "send_to_lia",
    "description": "Hand the request to LIA.",
    "parameters": {
        "type": "object",
        "properties": {"request": {"type": "string", "description": "words"}},
        "required": ["request"],
    },
    "behavior": "NON_BLOCKING",
}
EVENTS = {
    "name": "get_events_tool",
    "description": "Reads the agenda.",
    "parameters": {"type": "object", "properties": {}, "required": []},
}
MAILS = {
    "name": "search_emails_tool",
    "description": "Searches the mailbox.",
    "parameters": {"type": "object", "properties": {}, "required": []},
}


def _inputs(**overrides: object) -> LiveSetupInputs:
    base: dict[str, object] = {
        "model": AGENT,
        "voice": LIVE_PORTAL_VOICE,
        "thinking_level": None,
        "system_instruction": "You are LIA's voice.",
        "tool_declaration": DELEGATION,
        "preferences": LivePreferences(),
        "trigger_tokens": 25_000,
        "target_tokens": 8_000,
        "audio_transport": "webrtc",
    }
    base.update(overrides)
    return LiveSetupInputs(**base)  # type: ignore[arg-type]


def _direct(**overrides: object) -> LiveSetupInputs:
    return _inputs(tool_declaration=None, direct_tools=(EVENTS, MAILS), **overrides)


@pytest.fixture(autouse=True)
def _lia_live_lookups(monkeypatch: pytest.MonkeyPatch) -> None:
    """The live lookups LIA names its client tools after, pinned for these tests."""
    from src.domains.agents.telephony import live_tools

    monkeypatch.setattr(
        live_tools,
        "_SPECS",
        (
            live_tools.LiveToolSpec("get_events_tool", "event", "event", ()),
            live_tools.LiveToolSpec("search_emails_tool", "email", "email", ()),
        ),
    )


@pytest.fixture
def vendor() -> FishAudioVendor:
    workspace = FishAudioVendor(api_key=KEY)
    workspace.add_agent(AGENT, name="LIA live")
    return workspace


def _provider(vendor: FishAudioVendor) -> FishAudioLiveProvider:
    provider = FishAudioLiveProvider()
    provider._client = lambda api_key: FishAudioAgentsClient(  # type: ignore[method-assign]
        api_key, transport=httpx.MockTransport(vendor)
    )
    return provider


def _unstamped(metadata: dict[str, Any]) -> dict[str, Any]:
    """The metadata but the tool stamps a full read records (2026-12-17)."""
    return {
        key: value
        for key, value in metadata.items()
        if key
        not in (
            FISHAUDIO_LIVE_TOOL_STAMPS_METADATA_KEY,
            FISHAUDIO_LIVE_TOOLS_FULL_READ_AT_METADATA_KEY,
        )
    }


def _writes(vendor: FishAudioVendor) -> list[tuple[str, str]]:
    return [(method, path) for method, path, _body in vendor.calls if method != "GET"]


def _swept(outcome: str) -> float:
    return live_agent_tools_swept_total.labels(outcome=outcome)._value.get()


# -- registration and the seam's declarations ----------------------------------------


def test_the_provider_is_registered_as_a_vendor_billed_agent_provider() -> None:
    provider = PROVIDERS[ConnectorType.FISHAUDIO_LIVE]

    assert provider_by_id("fishaudio") is provider
    assert (provider.connection, provider.delegation_wire, provider.billing) == (
        "token",
        "tool",
        "vendor",
    )
    assert isinstance(provider, AgentSyncing)
    assert isinstance(provider, VendorBilling)


def test_the_capabilities_say_a_blocking_tool_wire_and_a_portal_voice() -> None:
    capabilities = FishAudioLiveProvider().capabilities_of(AGENT)

    assert capabilities.direct_tools and capabilities.portal_voice and capabilities.vendor_billed
    assert not (capabilities.async_delegation or capabilities.resumes or capabilities.thinking)
    assert FishAudioLiveProvider().thinking_levels_of(AGENT) == ()


@pytest.mark.parametrize("requested", ["websocket", "webrtc"])
def test_a_session_runs_on_the_one_wire_the_vendor_speaks(requested: str) -> None:
    assert served_audio_transport(FishAudioLiveProvider(), requested) == "webrtc"  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("connector_type", "requested", "served"),
    [
        (ConnectorType.GEMINI_LIVE, "webrtc", "websocket"),
        (ConnectorType.GPT_LIVE, "websocket", "webrtc"),
        (ConnectorType.ELEVENLABS_LIVE, "websocket", "websocket"),
        (ConnectorType.ELEVENLABS_LIVE, "webrtc", "webrtc"),
    ],
)
def test_every_provider_declares_the_wires_it_serves(
    connector_type: ConnectorType, requested: str, served: str
) -> None:
    assert served_audio_transport(PROVIDERS[connector_type], requested) == served  # type: ignore[arg-type]


# -- the form: models and voice ------------------------------------------------------


async def test_the_models_are_the_published_agents_named_after_themselves(
    vendor: FishAudioVendor,
) -> None:
    custom = default_config()
    custom["voice"] = {"engine": "fish_tts", "tts_model": "s2.1-pro", "voice_id": "v"}
    custom["llm"] = {"model": None, "custom": {"model": "my-own-model"}}
    vendor.add_agent("b" * 32, name="Support", config=custom)
    vendor.add_agent("c" * 32, name="Unfinished", published=False)

    models = await _provider(vendor).list_models(KEY)

    assert [(m.name, m.label, m.voice_model, m.llm) for m in models] == [
        (AGENT, "LIA live", "live3", "openai/gpt-6.1-terra-fast"),
        ("b" * 32, "Support", "s2.1-pro", "my-own-model"),
    ]
    assert all(m.provider == "fishaudio" and m.capabilities.portal_voice for m in models)


async def test_a_realtime_agent_is_named_after_the_one_model_it_runs(
    vendor: FishAudioVendor,
) -> None:
    """``mode: realtime`` runs ``realtime-1-mini`` alone, the agent's engine and LLM
    « kept, not used » (docs.fish.audio, read 2026-12-17): naming them would tell the
    person of models their sessions never hear."""
    realtime = default_config()
    realtime["mode"] = "realtime"
    vendor.add_agent("d" * 32, name="Realtime", config=realtime)

    models = await _provider(vendor).list_models(KEY)

    named = {m.name: (m.voice_model, m.llm) for m in models}
    assert named["d" * 32] == ("realtime-1-mini", "realtime-1-mini")
    # The default agent states no mode: its pipeline, its engine and its LLM, as before.
    assert named[AGENT] == ("live3", "openai/gpt-6.1-terra-fast")


async def test_the_voice_is_the_portals_no_list_no_sample(vendor: FishAudioVendor) -> None:
    provider = _provider(vendor)

    voices = await provider.list_voices(KEY)

    assert (voices.voices, voices.provenance) == ([], "portal")
    assert provider.knows_voice(LIVE_PORTAL_VOICE) and not provider.knows_voice("clara")
    assert await provider.expression_dialect(KEY, AGENT) is NO_CUES


# -- the tools LIA sends -------------------------------------------------------------


def test_a_client_tool_waits_for_its_result_within_the_vendors_bound() -> None:
    body = client_tool_body(EVENTS, timeout_seconds=500)

    assert body == {
        "name": "get_events_tool",
        "description": "Reads the agenda.",
        "tool_type": "client",
        "parameters": EVENTS["parameters"],
        "expects_response": True,
        "timeout_seconds": FISHAUDIO_AGENT_BLOCKING_TOOL_TIMEOUT_MAX_SECONDS,
    }


def _wait(own_deadline: int) -> int:
    """The agent's wait for a wire whose own deadline is ``own_deadline``."""
    return min(
        own_deadline + FISHAUDIO_AGENT_TOOL_WAIT_MARGIN_SECONDS,
        FISHAUDIO_AGENT_BLOCKING_TOOL_TIMEOUT_MAX_SECONDS,
    )


def test_a_set_carries_the_wait_of_its_wire_a_little_past_lias_own_deadline() -> None:
    # LIA's bridge (a chat turn) and its tool door (one lookup) answer at their
    # own deadline, in LIA's words: the agent must still be waiting then.
    delegated = set_bodies(_inputs())
    direct = set_bodies(_direct())

    assert [body["timeout_seconds"] for body in delegated] == [
        _wait(settings.live_delegation_timeout_seconds)
    ]
    assert {body["timeout_seconds"] for body in direct} == {
        _wait(settings.telephony_live_tool_timeout_seconds)
    }
    assert delegated[0]["timeout_seconds"] > settings.live_delegation_timeout_seconds
    assert "behavior" not in delegated[0]


def test_a_deadline_past_the_vendors_bound_is_held_to_the_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "live_delegation_timeout_seconds", 600)

    (body,) = set_bodies(_inputs())

    assert body["timeout_seconds"] == FISHAUDIO_AGENT_BLOCKING_TOOL_TIMEOUT_MAX_SECONDS


def test_the_setup_tells_the_browser_the_wait_the_tools_were_created_with() -> None:
    provider = FishAudioLiveProvider()

    assert provider.build_setup(_inputs()) == {
        "client_tool_timeout_seconds": set_bodies(_inputs())[0]["timeout_seconds"]
    }
    assert provider.build_setup(_direct()) == {
        "client_tool_timeout_seconds": set_bodies(_direct())[0]["timeout_seconds"]
    }


# -- the credential ------------------------------------------------------------------


async def test_the_credential_is_the_vendors_session_token_handed_over_whole(
    vendor: FishAudioVendor,
) -> None:
    now = datetime.now(UTC)

    credential = await _provider(vendor).mint(
        KEY,
        _inputs(system_instruction="Say {{nothing}} of this."),
        expires_at=now + timedelta(minutes=10),
        connect_deadline_at=now + timedelta(seconds=45),
    )

    token = json.loads(credential.name)
    assert token["transport"] == "livekit" and token["token"] and token["livekit_url"]
    sent = vendor.sessions[token["session_id"]]["request"]
    assert sent == {
        "agent_id": AGENT,
        # LIA renders the whole prompt: a doubled brace in it is a value's, never a variable.
        "overrides": {"system_prompt": "Say { {nothing} } of this."},
        # ONE clock, the mandate's; nothing of the tools' payloads on the wire.
        "context": {"current_time": False},
        "tool_events": False,
    }
    # LIA's own window is the shorter one here.
    assert credential.connect_deadline_at == now + timedelta(seconds=45)


async def test_the_vendors_own_join_deadline_bounds_the_connection(
    vendor: FishAudioVendor, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = _provider(vendor)
    soon = datetime.now(UTC) + timedelta(seconds=20)
    created = FishAudioAgentsClient.create_session

    async def _expiring(self: FishAudioAgentsClient, body: dict[str, Any]) -> dict[str, Any]:
        return {**await created(self, body), "expires_at": soon.isoformat()}

    monkeypatch.setattr(FishAudioAgentsClient, "create_session", _expiring)

    credential = await provider.mint(
        KEY,
        _inputs(),
        expires_at=datetime.now(UTC) + timedelta(minutes=10),
        connect_deadline_at=datetime.now(UTC) + timedelta(seconds=45),
    )

    assert credential.connect_deadline_at == soon


async def test_a_transport_the_browser_does_not_speak_is_refused_and_its_session_ended(
    vendor: FishAudioVendor, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = _provider(vendor)
    created = FishAudioAgentsClient.create_session

    async def _other(self: FishAudioAgentsClient, body: dict[str, Any]) -> dict[str, Any]:
        return {**await created(self, body), "transport": "carrier-pigeon"}

    monkeypatch.setattr(FishAudioAgentsClient, "create_session", _other)

    with pytest.raises(Exception, match="unsupported_transport"):
        await provider.mint(
            KEY,
            _inputs(),
            expires_at=datetime.now(UTC) + timedelta(minutes=10),
            connect_deadline_at=datetime.now(UTC) + timedelta(seconds=45),
        )

    assert ("POST", "/v1/agent/sessions/sess_0001/end") in _writes(vendor)


@pytest.mark.parametrize(
    "url",
    [
        "wss://another-project.livekit.cloud",
        "wss://fish-agent-dn1z7qaf.livekit.cloud.evil.example",
        "ws://fish-agent-dn1z7qaf.livekit.cloud",
        # The page's policy names the host on its default port alone.
        "wss://fish-agent-dn1z7qaf.livekit.cloud:8443",
        "not a url",
        None,
    ],
)
async def test_a_media_host_lia_does_not_know_is_refused_in_words_never_left_to_the_csp(
    vendor: FishAudioVendor, monkeypatch: pytest.MonkeyPatch, url: object
) -> None:
    # The browser's content policy names the vendor's media host exactly: a
    # session on another host would be blocked there in silence.
    provider = _provider(vendor)
    created = FishAudioAgentsClient.create_session

    async def _elsewhere(self: FishAudioAgentsClient, body: dict[str, Any]) -> dict[str, Any]:
        return {**await created(self, body), "livekit_url": url}

    monkeypatch.setattr(FishAudioAgentsClient, "create_session", _elsewhere)

    with pytest.raises(Exception, match="media_host_unknown"):
        await provider.mint(
            KEY,
            _inputs(),
            expires_at=datetime.now(UTC) + timedelta(minutes=10),
            connect_deadline_at=datetime.now(UTC) + timedelta(seconds=45),
        )
    accepted, words = await provider.probe(KEY, _inputs(), timeout=5)

    assert not accepted and "media host" in words
    assert (
        unserved_token(
            {"transport": "livekit", "livekit_url": f"wss://{FISHAUDIO_AGENTS_LIVEKIT_HOST}:443"}
        )
        is None
    )
    assert [s["status"] for s in vendor.sessions.values()] == ["failed", "failed"]


# -- the agent, prepared -------------------------------------------------------------


async def test_the_first_start_grants_and_attaches_in_one_publication_keeping_the_opening(
    vendor: FishAudioVendor,
) -> None:
    theirs = vendor.add_tool({"name": "book_a_table", "tool_type": "webhook"})
    vendor.agents[AGENT]["overrides_allowed"] = ["language"]
    vendor.agents[AGENT]["draft"]["tools"]["tool_ids"] = [theirs]
    # The person opens with a generated greeting, set on the portal.
    vendor.agents[AGENT]["draft"]["prompt"]["first_message_mode"] = "prompt"
    vendor._publish(vendor.agents[AGENT], title="theirs")
    stored: dict[str, Any] = {"model": AGENT}

    metadata = await _provider(vendor).sync_agent(KEY, stored, _inputs())

    (fingerprint,) = metadata[FISHAUDIO_LIVE_TOOLS_METADATA_KEY]
    tool_ids = metadata[FISHAUDIO_LIVE_TOOLS_METADATA_KEY][fingerprint]
    live = vendor.live_config(AGENT)
    assert vendor.agents[AGENT]["overrides_allowed"] == ["language", "system_prompt"]
    assert live["tools"]["tool_ids"] == tool_ids
    # The opening is the portal's (owner decision 2026-12-17): never set to silence.
    assert live["prompt"]["first_message_mode"] == "prompt"
    assert vendor.tools[tool_ids[0]]["name"] == "send_to_lia"
    assert metadata[FISHAUDIO_LIVE_TOOL_KINDS_METADATA_KEY] == {"delegation": fingerprint}
    # The person's own tool is detached, never deleted; the stored dict is untouched.
    assert theirs in vendor.tools
    assert stored == {"model": AGENT}
    assert _writes(vendor).count(("POST", f"/v1/agent/agents/{AGENT}/publish")) == 1


async def test_a_second_start_of_the_same_kind_writes_nothing(vendor: FishAudioVendor) -> None:
    provider = _provider(vendor)
    metadata = await provider.sync_agent(KEY, {}, _inputs())
    vendor.calls.clear()

    again = await provider.sync_agent(KEY, metadata, _inputs())

    assert _unstamped(again) == _unstamped(metadata)
    # The tools it read in full are stamped: the next opening reads none of them.
    (ids,) = again[FISHAUDIO_LIVE_TOOLS_METADATA_KEY].values()
    assert set(again[FISHAUDIO_LIVE_TOOL_STAMPS_METADATA_KEY]) == set(ids)
    assert _writes(vendor) == []


async def test_a_second_start_reads_the_agent_and_each_tool_once(vendor: FishAudioVendor) -> None:
    # Latency lot (2026-12-16): the recorded tools are read ahead, beside the
    # version and the agent — and that read is the one the holding verifies.
    provider = _provider(vendor)
    metadata = await provider.sync_agent(KEY, {}, _direct())
    vendor.calls.clear()

    await provider.sync_agent(KEY, metadata, _direct())

    reads = vendor.paths("GET")
    tool_reads = [path for path in reads if "/tools/" in path]
    assert len(tool_reads) == len(set(tool_reads)) > 0
    assert sum(path.endswith(f"/agents/{AGENT}") for path in reads) == 1


async def _stamped_start(vendor: FishAudioVendor) -> tuple[FishAudioLiveProvider, dict[str, Any]]:
    """Two starts: the first creates the set, the second reads it in full and stamps it."""
    provider = _provider(vendor)
    metadata = await provider.sync_agent(KEY, {}, _direct())
    metadata = await provider.sync_agent(KEY, metadata, _direct())
    vendor.calls.clear()
    return provider, metadata


def _tool_reads(vendor: FishAudioVendor) -> list[str]:
    return [path for path in vendor.paths("GET") if "/tools/" in path]


async def test_a_stamped_set_is_vouched_for_by_one_listing(vendor: FishAudioVendor) -> None:
    # Latency lot (2026-12-17): 74 reads per opening became one listing.
    provider, metadata = await _stamped_start(vendor)

    again = await provider.sync_agent(KEY, metadata, _direct())

    assert _tool_reads(vendor) == []
    assert vendor.paths("GET").count("/v1/agent/tools") == 1
    assert _writes(vendor) == []
    assert again == metadata


async def test_a_day_after_the_last_full_read_every_tool_is_read_again(
    vendor: FishAudioVendor,
) -> None:
    # A change the vendor made without moving a stamp is still seen within a day.
    provider, metadata = await _stamped_start(vendor)
    ((fingerprint, ids),) = metadata[FISHAUDIO_LIVE_TOOLS_METADATA_KEY].items()
    a_day_ago = datetime.now(UTC) - timedelta(hours=25)
    stale = {
        **metadata,
        FISHAUDIO_LIVE_TOOLS_FULL_READ_AT_METADATA_KEY: {fingerprint: a_day_ago.isoformat()},
    }

    again = await provider.sync_agent(KEY, stale, _direct())

    assert sorted(_tool_reads(vendor)) == sorted(f"/v1/agent/tools/{tool_id}" for tool_id in ids)
    read_at = datetime.fromisoformat(
        again[FISHAUDIO_LIVE_TOOLS_FULL_READ_AT_METADATA_KEY][fingerprint]
    )
    assert read_at > a_day_ago + timedelta(hours=24)


async def test_a_full_read_of_one_set_vouches_nothing_for_the_other(
    vendor: FishAudioVendor,
) -> None:
    # Cold review 2026-12-17: the date was the connector's, so a direct session's
    # full read let the delegated set be trusted for days without one.
    provider = _provider(vendor)
    metadata = await provider.sync_agent(KEY, {}, _inputs())
    metadata = await provider.sync_agent(KEY, metadata, _inputs())  # delegated set, read in full
    metadata = await provider.sync_agent(KEY, metadata, _direct())
    metadata = await provider.sync_agent(KEY, metadata, _direct())  # direct set, read in full
    kinds = metadata[FISHAUDIO_LIVE_TOOL_KINDS_METADATA_KEY]
    a_day_ago = (datetime.now(UTC) - timedelta(hours=25)).isoformat()
    dates = dict(metadata[FISHAUDIO_LIVE_TOOLS_FULL_READ_AT_METADATA_KEY])
    dates[kinds["delegation"]] = a_day_ago  # the delegated set's last full read: a day ago
    vendor.calls.clear()

    await provider.sync_agent(
        KEY, {**metadata, FISHAUDIO_LIVE_TOOLS_FULL_READ_AT_METADATA_KEY: dates}, _inputs()
    )

    delegated = metadata[FISHAUDIO_LIVE_TOOLS_METADATA_KEY][kinds["delegation"]]
    assert sorted(_tool_reads(vendor)) == sorted(f"/v1/agent/tools/{t}" for t in delegated)


async def test_a_tool_edited_on_the_portal_is_read_and_rewritten(vendor: FishAudioVendor) -> None:
    provider, metadata = await _stamped_start(vendor)
    (ids,) = metadata[FISHAUDIO_LIVE_TOOLS_METADATA_KEY].values()
    sent = dict(vendor.tools[ids[0]])
    # The portal's save moves the stamp, as every write does (measured 2026-12-17).
    vendor.tools[ids[0]]["description"] = "Edited by hand."
    vendor.touch_tool(ids[0])

    again = await provider.sync_agent(KEY, metadata, _direct())

    assert _tool_reads(vendor) == [f"/v1/agent/tools/{ids[0]}"]
    assert vendor.tools[ids[0]]["description"] == sent["description"]
    # Rewritten, its stamp moved again: the next opening reads it in full.
    assert ids[0] not in again[FISHAUDIO_LIVE_TOOL_STAMPS_METADATA_KEY]
    vendor.calls.clear()
    await provider.sync_agent(KEY, again, _direct())
    assert _tool_reads(vendor) == [f"/v1/agent/tools/{ids[0]}"]


async def test_a_tool_deleted_on_the_portal_is_created_again(vendor: FishAudioVendor) -> None:
    provider, metadata = await _stamped_start(vendor)
    (ids,) = metadata[FISHAUDIO_LIVE_TOOLS_METADATA_KEY].values()
    del vendor.tools[ids[0]]

    again = await provider.sync_agent(KEY, metadata, _direct())

    # Not listed, it is read by id — a listing never declares a tool lost — and re-created.
    assert f"/v1/agent/tools/{ids[0]}" in _tool_reads(vendor)
    (repaired,) = again[FISHAUDIO_LIVE_TOOLS_METADATA_KEY].values()
    assert repaired[0] != ids[0] and repaired[0] in vendor.tools
    assert repaired[1:] == ids[1:]


async def test_the_other_mode_gets_its_own_set_and_the_first_one_is_kept(
    vendor: FishAudioVendor,
) -> None:
    provider = _provider(vendor)
    delegated = await provider.sync_agent(KEY, {}, _inputs())

    both = await provider.sync_agent(KEY, delegated, _direct())

    kinds = both[FISHAUDIO_LIVE_TOOL_KINDS_METADATA_KEY]
    direct_ids = both[FISHAUDIO_LIVE_TOOLS_METADATA_KEY][kinds["direct"]]
    delegation_ids = both[FISHAUDIO_LIVE_TOOLS_METADATA_KEY][kinds["delegation"]]
    # A direct session never sees the delegation, and going back re-creates nothing.
    assert vendor.live_config(AGENT)["tools"]["tool_ids"] == direct_ids
    assert [vendor.tools[i]["name"] for i in direct_ids] == [
        "get_events_tool",
        "search_emails_tool",
    ]
    assert set(delegation_ids) <= set(vendor.tools)


async def test_a_body_lia_changed_retires_the_set_its_kind_held(
    vendor: FishAudioVendor, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = _provider(vendor)
    first = await provider.sync_agent(KEY, {}, _inputs())
    (old_id,) = next(iter(first[FISHAUDIO_LIVE_TOOLS_METADATA_KEY].values()))
    freed = _swept("freed")
    monkeypatch.setattr(settings, "live_delegation_timeout_seconds", 45)

    second = await provider.sync_agent(KEY, first, _inputs())

    (new_id,) = next(iter(second[FISHAUDIO_LIVE_TOOLS_METADATA_KEY].values()))
    assert new_id != old_id
    assert len(second[FISHAUDIO_LIVE_TOOLS_METADATA_KEY]) == 1
    assert old_id not in vendor.tools
    assert vendor.tools[new_id]["timeout_seconds"] == _wait(45)
    assert _swept("freed") == freed + 1


async def test_an_orphan_named_as_lias_is_released_and_the_persons_tool_is_not(
    vendor: FishAudioVendor,
) -> None:
    theirs = vendor.add_tool({"name": "book_a_table", "tool_type": "client"})
    orphan = vendor.add_tool({"name": "send_to_lia", "tool_type": "client"})
    vendor.agents[AGENT]["draft"]["tools"]["tool_ids"] = [theirs, orphan]
    vendor._publish(vendor.agents[AGENT], title="before")

    await _provider(vendor).sync_agent(KEY, {}, _inputs())

    assert theirs in vendor.tools
    assert orphan not in vendor.tools


async def test_a_refused_publication_removes_the_tools_it_created(
    vendor: FishAudioVendor,
) -> None:
    vendor.refusals[("POST", "/publish")] = 500

    with pytest.raises(FishAudioAgentsError):
        await _provider(vendor).sync_agent(KEY, {}, _inputs())

    assert vendor.tools == {}


async def test_the_persons_pending_edits_refuse_the_start_and_leave_nothing_behind(
    vendor: FishAudioVendor,
) -> None:
    vendor.agents[AGENT]["draft"]["voice"]["voice_id"] = "nora"

    with pytest.raises(LiveAgentNotReady) as refusal:
        await _provider(vendor).sync_agent(KEY, {}, _inputs())

    assert refusal.value.reason == "draft_pending"
    assert vendor.tools == {}
    assert len(vendor.agents[AGENT]["versions"]) == 1


async def test_an_agent_never_published_refuses_the_start(vendor: FishAudioVendor) -> None:
    vendor.add_agent("d" * 32, published=False)

    with pytest.raises(LiveAgentNotReady) as refusal:
        await _provider(vendor).sync_agent(KEY, {}, _inputs(model="d" * 32))

    assert refusal.value.reason == "unpublished"
    assert vendor.tools == {}


# -- the probe -----------------------------------------------------------------------


async def test_the_probe_opens_a_real_session_and_ends_it(vendor: FishAudioVendor) -> None:
    vendor.agents[AGENT]["overrides_allowed"] = []

    verdict = await _provider(vendor).probe(KEY, _inputs(), timeout=5)

    assert verdict == (True, "ok")
    assert vendor.agents[AGENT]["overrides_allowed"] == ["system_prompt"]
    assert vendor.sessions["sess_0001"]["status"] == "failed"  # ended before anyone joined
    # A probe attaches nothing: the first session prepares the agent.
    assert vendor.tools == {}


async def test_the_probe_refuses_in_words_an_agent_never_published(
    vendor: FishAudioVendor,
) -> None:
    vendor.add_agent("d" * 32, published=False)

    accepted, words = await _provider(vendor).probe(KEY, _inputs(model="d" * 32), timeout=5)

    assert not accepted
    assert "publish" in words.lower()
    # Read on the agent itself: no session was asked of an agent that cannot run one.
    assert vendor.sessions == {}


@pytest.mark.parametrize(
    ("status", "expected"),
    # A conflict on a PUBLISHED agent is not « never published »: it is not guessed.
    [(402, "credit"), (409, "http_409"), (429, "http_429"), (500, "http_500")],
)
async def test_the_probe_reports_the_vendors_refusal(
    vendor: FishAudioVendor, status: int, expected: str
) -> None:
    vendor.refusals[("POST", "/sessions")] = status

    accepted, words = await _provider(vendor).probe(KEY, _inputs(), timeout=5)

    assert not accepted
    assert expected in words


async def test_the_probe_reports_a_vendor_that_does_not_answer(vendor: FishAudioVendor) -> None:
    vendor.transport_failures[("POST", "/sessions")] = httpx.ReadTimeout

    accepted, words = await _provider(vendor).probe(KEY, _inputs(), timeout=5)

    assert not accepted
    assert KEY not in words


# -- the bill ------------------------------------------------------------------------


def _settled(vendor: FishAudioVendor, **fields: Any) -> str:
    vendor.sessions["sess_done"] = {
        "session_id": "sess_done",
        "agent_id": AGENT,
        "status": "completed",
        "duration_seconds": 47,
        "items": [
            {"type": "message", "role": "user", "content": "…", "llm_usage": None},
            {
                "type": "message",
                "role": "assistant",
                "llm_usage": {"tokens": [{"model": "openai/gpt-6.1-terra-fast", "tokens": 3}]},
            },
            {
                "type": "message",
                "role": "assistant",
                "llm_usage": {"tokens": [{"model": "openai/gpt-6.1-terra-fast", "tokens": 9}]},
            },
        ],
        **fields,
    }
    return "sess_done"


async def test_the_bill_states_the_vendors_duration_and_no_amount_it_never_gave(
    vendor: FishAudioVendor,
) -> None:
    bill = await _provider(vendor).conversation_bill(KEY, _settled(vendor), timeout=5)

    assert bill is not None
    assert (bill.provider, bill.duration_seconds, bill.llm_model) == (
        "fishaudio",
        47,
        "openai/gpt-6.1-terra-fast",
    )
    assert bill.cost_usd is None and bill.credits is None


@pytest.mark.parametrize("status", ["pending", "active"])
async def test_a_session_the_vendor_has_not_settled_states_no_bill_yet(
    vendor: FishAudioVendor, status: str
) -> None:
    session_id = _settled(vendor, status=status, duration_seconds=None)

    assert await _provider(vendor).conversation_bill(KEY, session_id, timeout=5) is None


async def test_a_bill_of_another_agent_or_one_that_cannot_be_read_is_none(
    vendor: FishAudioVendor,
) -> None:
    provider = _provider(vendor)
    session_id = _settled(vendor)

    assert (
        await provider.conversation_bill(KEY, session_id, timeout=5, expected_model="b" * 32)
        is None
    )
    assert await provider.conversation_bill(KEY, "sess_unknown", timeout=5) is None


async def test_no_sample_is_offered_for_a_portal_voice(vendor: FishAudioVendor) -> None:
    with pytest.raises(Exception, match="portal_voice"):
        await _provider(vendor).sample_voice(KEY, LIVE_PORTAL_VOICE, "Hello")


# -- two connectors, one agent -------------------------------------------------------


async def test_a_second_connector_on_the_same_agent_adopts_the_set_it_carries(
    vendor: FishAudioVendor,
) -> None:
    """Production 2026-11-18: two accounts on one agent each kept a copy, and republished it in turn."""
    provider = _provider(vendor)
    first = await provider.sync_agent(KEY, {"model": AGENT}, _direct())
    (carried,) = first[FISHAUDIO_LIVE_TOOLS_METADATA_KEY].values()
    versions = len(vendor.agents[AGENT]["versions"])
    vendor.calls.clear()

    second = await provider.sync_agent(KEY, {"model": AGENT}, _direct())

    # The other connector records the very tools the agent runs: nothing is
    # created, published or released for it.
    assert second[FISHAUDIO_LIVE_TOOLS_METADATA_KEY] == first[FISHAUDIO_LIVE_TOOLS_METADATA_KEY]
    assert (
        second[FISHAUDIO_LIVE_TOOL_KINDS_METADATA_KEY]
        == first[FISHAUDIO_LIVE_TOOL_KINDS_METADATA_KEY]
    )
    assert _writes(vendor) == []
    assert len(vendor.agents[AGENT]["versions"]) == versions
    assert set(vendor.tools) == set(carried)

    # Going back to the first connector costs nothing either.
    vendor.calls.clear()
    assert _unstamped(await provider.sync_agent(KEY, first, _direct())) == _unstamped(first)
    assert _writes(vendor) == []


async def test_adopting_releases_the_copy_this_connector_held(vendor: FishAudioVendor) -> None:
    """The state production was in: each connector held its copy, the agent ran the other's."""
    provider = _provider(vendor)
    mine = await provider.sync_agent(KEY, {}, _direct())
    (my_ids,) = mine[FISHAUDIO_LIVE_TOOLS_METADATA_KEY].values()
    theirs = [vendor.add_tool(dict(vendor.tools[tool_id])) for tool_id in my_ids]
    vendor.agents[AGENT]["draft"]["tools"]["tool_ids"] = theirs
    vendor._publish(vendor.agents[AGENT], title="the sibling connector's")
    versions = len(vendor.agents[AGENT]["versions"])

    after = await provider.sync_agent(KEY, mine, _direct())

    (kept,) = after[FISHAUDIO_LIVE_TOOLS_METADATA_KEY].values()
    assert kept == theirs
    assert len(vendor.agents[AGENT]["versions"]) == versions
    # One set lives in the workspace: the copy nothing names any more is released.
    assert set(vendor.tools) == set(theirs)


async def test_a_carried_set_that_no_longer_holds_lias_bodies_is_not_adopted(
    vendor: FishAudioVendor,
) -> None:
    provider = _provider(vendor)
    first = await provider.sync_agent(KEY, {}, _direct())
    (carried,) = first[FISHAUDIO_LIVE_TOOLS_METADATA_KEY].values()
    vendor.tools[carried[0]]["description"] = "edited on the portal"

    second = await provider.sync_agent(KEY, {}, _direct())

    (own,) = second[FISHAUDIO_LIVE_TOOLS_METADATA_KEY].values()
    assert set(own).isdisjoint(carried)
    assert vendor.live_config(AGENT)["tools"]["tool_ids"] == own
    assert [vendor.tools[tool_id]["description"] for tool_id in own] == [
        EVENTS["description"],
        MAILS["description"],
    ]


async def test_an_adoption_publishes_nothing_so_pending_edits_do_not_refuse_it(
    vendor: FishAudioVendor,
) -> None:
    """Nothing is published for a set the agent already runs: the person's draft is not LIA's concern."""
    provider = _provider(vendor)
    first = await provider.sync_agent(KEY, {}, _inputs())
    versions = len(vendor.agents[AGENT]["versions"])
    vendor.agents[AGENT]["draft"]["voice"]["voice_id"] = "nora"

    second = await provider.sync_agent(KEY, {}, _inputs())

    assert second[FISHAUDIO_LIVE_TOOLS_METADATA_KEY] == first[FISHAUDIO_LIVE_TOOLS_METADATA_KEY]
    assert len(vendor.agents[AGENT]["versions"]) == versions


async def test_tools_that_cannot_be_read_adopt_nothing_and_never_cost_the_start(
    vendor: FishAudioVendor,
) -> None:
    """Adoption is an economy: a vendor that fails on it leaves the start as it always was."""
    provider = _provider(vendor)
    first = await provider.sync_agent(KEY, {}, _inputs())
    (carried,) = first[FISHAUDIO_LIVE_TOOLS_METADATA_KEY].values()
    vendor.refusals[("GET", f"/tools/{carried[0]}")] = 500

    second = await provider.sync_agent(KEY, {}, _inputs())

    (own,) = second[FISHAUDIO_LIVE_TOOLS_METADATA_KEY].values()
    assert own != carried
    assert vendor.live_config(AGENT)["tools"]["tool_ids"] == own
