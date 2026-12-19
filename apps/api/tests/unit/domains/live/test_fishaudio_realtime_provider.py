"""Fish Audio's Realtime API as a model of the Fish Audio Live connector (2026-12-17).

The shapes are the ones measured that day in a real Chromium on the owner's key: the
token minted on ``POST /v1/auth/tokens``, the ``session.update`` the vendor took, its
``GET /apikey/self`` and ``GET /model`` answers.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest

from src.core.config import settings
from src.core.constants import (
    FISHAUDIO_AGENT_REALTIME_MODEL,
    FISHAUDIO_REALTIME_SAMPLE_RATE,
    FISHAUDIO_TOKEN_SESSION_SECONDS_MAX,
    FISHAUDIO_TOKEN_TTL_SECONDS_MIN,
)
from src.domains.connectors.models import ConnectorType
from src.domains.live.preferences import LivePreferences
from src.domains.live.providers import (
    MODEL_PROVIDERS,
    AgentSyncing,
    LanguageVoices,
    VendorBilling,
    all_providers,
    connector_models,
    connector_provider,
    fishaudio_realtime,
    live_provider_of,
    provider_by_id,
    served_audio_transport,
    voices_provider_of,
)
from src.domains.live.providers.fishaudio_live import FishAudioLiveProvider
from src.domains.live.providers.fishaudio_realtime import (
    FishAudioRealtimeProvider,
    FishAudioRealtimeRefused,
    session_config,
)
from src.domains.live.providers.protocol import LiveSetupInputs
from src.domains.live.schemas import LiveModel, LiveModelCapabilitiesResponse

pytestmark = pytest.mark.unit

MODEL = FISHAUDIO_AGENT_REALTIME_MODEL
VOICE = "5a6c59358bf045998201643ca0ecfa4b"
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
ORIGIN = "https://lia.example"


def _inputs(**overrides: object) -> LiveSetupInputs:
    base: dict[str, object] = {
        "model": MODEL,
        "voice": VOICE,
        "thinking_level": None,
        "system_instruction": "You are LIA's voice.",
        "tool_declaration": DELEGATION,
        "preferences": LivePreferences(),
        "trigger_tokens": 25_000,
        "target_tokens": 8_000,
    }
    base.update(overrides)
    return LiveSetupInputs(**base)  # type: ignore[arg-type]


class _Vendor:
    """The vendor's answers by path, every request kept."""

    def __init__(self, answers: dict[str, httpx.Response]) -> None:
        self.answers = answers
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.answers[request.url.path]

    def client(self, api_key: str, *, timeout: float) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url="https://api.fish.audio",
            transport=httpx.MockTransport(self.handle),
            headers={"Authorization": f"Bearer {api_key}"},
        )


@pytest.fixture
def vendor(monkeypatch: pytest.MonkeyPatch) -> _Vendor:
    found = _Vendor({})
    monkeypatch.setattr(fishaudio_realtime, "_client", found.client)
    monkeypatch.setattr(settings, "cors_origins", [ORIGIN])
    return found


def _scoped(*scopes: str) -> httpx.Response:
    return httpx.Response(200, json={"key_type": "scoped", "effective_scopes": list(scopes)})


# -- the door ---------------------------------------------------------------------------


def test_the_connector_runs_its_realtime_model_on_its_own_wire_and_its_agents_on_theirs() -> None:
    realtime = live_provider_of(ConnectorType.FISHAUDIO_LIVE, MODEL)
    agent = live_provider_of(ConnectorType.FISHAUDIO_LIVE, "a" * 32)
    assert isinstance(realtime, FishAudioRealtimeProvider)
    assert isinstance(agent, FishAudioLiveProvider)
    assert agent is connector_provider(ConnectorType.FISHAUDIO_LIVE)
    # One id on the wire for both: the browser picks the transport by the audio wire.
    assert realtime.provider_id == agent.provider_id == "fishaudio"
    assert provider_by_id("fishaudio", MODEL) is realtime
    assert provider_by_id("fishaudio") is agent
    assert provider_by_id("fishaudio", "a" * 32) is agent
    # The other connectors declare no second wire.
    assert set(MODEL_PROVIDERS) == {ConnectorType.FISHAUDIO_LIVE}
    gemini = connector_provider(ConnectorType.GEMINI_LIVE)
    assert live_provider_of(ConnectorType.GEMINI_LIVE, MODEL) is gemini


def test_the_realtime_wire_is_a_tariffed_token_socket_with_no_agent_and_no_vendor_bill() -> None:
    realtime = live_provider_of(ConnectorType.FISHAUDIO_LIVE, MODEL)
    assert (realtime.connection, realtime.billing, realtime.delegation_wire) == (
        "token",
        "tariff",
        "tool",
    )
    assert served_audio_transport(realtime, "webrtc") == "websocket"
    assert not isinstance(realtime, AgentSyncing)
    assert not isinstance(realtime, VendorBilling)
    # A rehearsal in a practised language is told which voice speaks it.
    assert isinstance(realtime, LanguageVoices)
    assert realtime.voice_language == "bound"
    assert realtime in all_providers()
    assert voices_provider_of(ConnectorType.FISHAUDIO_LIVE) is realtime


def test_the_capabilities_say_sequential_calls_no_resumption_and_direct_tools() -> None:
    capabilities = FishAudioRealtimeProvider().capabilities_of(MODEL)
    assert capabilities.direct_tools
    assert not capabilities.async_delegation
    assert not capabilities.resumes
    assert not capabilities.portal_voice
    assert not capabilities.vendor_billed
    assert FishAudioRealtimeProvider().thinking_levels_of(MODEL) == ()


async def test_a_connector_lists_its_agents_then_its_realtime_model() -> None:
    class _Agents:
        provider_id = "fishaudio"
        connector_type = ConnectorType.FISHAUDIO_LIVE

        async def list_models(self, api_key: str) -> list[LiveModel]:
            return [_model("a" * 32)]

    class _Realtime:
        async def list_models(self, api_key: str) -> list[LiveModel]:
            return [_model(MODEL)]

    realtime: Any = _Realtime()
    wires = {ConnectorType.FISHAUDIO_LIVE: {MODEL: realtime}}
    agents: Any = _Agents()
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("src.domains.live.providers.MODEL_PROVIDERS", wires)
        names = [model.name for model in await connector_models(agents, KEY)]
    assert names == ["a" * 32, MODEL]


def _model(name: str) -> LiveModel:
    return LiveModel(
        provider="fishaudio",
        name=name,
        capabilities=LiveModelCapabilitiesResponse(
            async_delegation=False,
            delivery_scheduling=False,
            reports_idle=False,
            cancels_on_interruption=False,
            configurable_vad=False,
            resumes=False,
            thinking=False,
        ),
    )


# -- the setup the browser sends ----------------------------------------------------------


def test_the_setup_is_the_session_the_vendor_took_on_2026_12_17() -> None:
    setup = FishAudioRealtimeProvider().build_setup(_inputs())
    # The socket names the model in its query; the session is the first update.
    assert setup["model"] == MODEL
    session = setup["session"]
    pcm = {"type": "audio/pcm", "rate": FISHAUDIO_REALTIME_SAMPLE_RATE}
    assert session["type"] == "realtime"
    assert session["instructions"] == "You are LIA's voice."
    assert session["output_modalities"] == ["audio"]
    assert session["audio"]["input"]["format"] == pcm
    assert session["audio"]["output"] == {"format": pcm, "voice": VOICE}
    assert session["audio"]["input"]["turn_detection"] == {
        "type": "semantic_vad",
        "eagerness": "auto",
        "create_response": True,
        "interrupt_response": True,
    }
    # The delegation is ONE function tool; Gemini's own words never reach this wire.
    assert session["tools"] == [
        {
            "type": "function",
            "name": "send_to_lia",
            "description": "Hand the request to LIA.",
            "parameters": DELEGATION["parameters"],
        }
    ]
    assert session["tool_choice"] == "auto"


def test_the_sessions_language_is_named_to_the_model_and_the_recognition() -> None:
    """Left to the vendor's ``auto``, the lines said while a call was pending came in
    English under a French mandate (measured 2026-12-17)."""
    french = session_config(_inputs(language="fr"))
    assert french["fish"] == {"language": "fr"}
    assert french["audio"]["input"]["transcription"] == {"language": "fr"}
    # The backend's Chinese is the vendor's ISO code.
    assert session_config(_inputs(language="zh-CN"))["fish"] == {"language": "zh"}
    # A record written before the field: the vendor guesses, as it did.
    unknown = session_config(_inputs())
    assert "fish" not in unknown
    assert unknown["audio"]["input"]["transcription"] == {}


def test_a_direct_session_declares_the_read_tools_and_none_declares_no_call() -> None:
    direct = session_config(_inputs(tool_declaration=None, direct_tools=(EVENTS,)))
    assert [tool["name"] for tool in direct["tools"]] == ["get_events_tool"]
    bare = session_config(_inputs(tool_declaration=None, direct_tools=()))
    assert (bare["tools"], bare["tool_choice"]) == ([], "none")


def test_a_voice_is_a_library_id_the_portal_sentinel_is_none() -> None:
    provider = FishAudioRealtimeProvider()
    assert provider.knows_voice(VOICE)
    for refused in ("agent", VOICE.upper(), VOICE[:-1], f"{VOICE}0", "Kore"):
        assert not provider.knows_voice(refused)


# -- the token the browser connects with -------------------------------------------------


async def test_the_token_is_single_use_bound_to_lias_origins_and_outlives_any_cap(
    vendor: _Vendor,
) -> None:
    vendor.answers["/v1/auth/tokens"] = httpx.Response(
        201, json={"token": "ek-fish-abc", "expires_in": 60, "single_use": True}
    )
    now = datetime.now(UTC)
    credential = await FishAudioRealtimeProvider().mint(
        KEY,
        _inputs(),
        expires_at=now + timedelta(minutes=10),
        connect_deadline_at=now + timedelta(seconds=5),
    )
    assert credential.name == "ek-fish-abc"
    body = json.loads(vendor.requests[0].content)
    assert body["scopes"] == ["realtime:write"]
    assert body["allowed_origins"] == [ORIGIN]
    # A token's own life is the connection window, held to the vendor's floor.
    assert body["ttl_seconds"] == FISHAUDIO_TOKEN_TTL_SECONDS_MIN
    # « One conversation per connection »: LIA's own clock ends the session, never
    # the token — an extension cannot reconnect without losing the conversation.
    assert body["max_session_duration_seconds"] == FISHAUDIO_TOKEN_SESSION_SECONDS_MAX
    assert vendor.requests[0].headers["Authorization"] == f"Bearer {KEY}"


async def test_a_token_a_device_holds_is_bound_to_no_page_origin(vendor: _Vendor) -> None:
    # A device's socket carries no page origin (design 2026-12-17 § 3.5): the token stays
    # single-use, short-lived and scoped to the realtime API, but names no origin to match.
    vendor.answers["/v1/auth/tokens"] = httpx.Response(
        201, json={"token": "ek-fish-dev", "expires_in": 60, "single_use": True}
    )
    now = datetime.now(UTC)
    credential = await FishAudioRealtimeProvider().mint(
        KEY,
        _inputs(),
        expires_at=now + timedelta(minutes=10),
        connect_deadline_at=now + timedelta(seconds=5),
        holder="device",
    )
    assert credential.name == "ek-fish-dev"
    body = json.loads(vendor.requests[0].content)
    assert "allowed_origins" not in body
    assert body["scopes"] == ["realtime:write"]
    assert body["ttl_seconds"] == FISHAUDIO_TOKEN_TTL_SECONDS_MIN


async def test_a_key_that_cannot_mint_is_a_refusal_naming_the_vendors_code(
    vendor: _Vendor,
) -> None:
    vendor.answers["/v1/auth/tokens"] = httpx.Response(
        403, json={"code": "classic_key_cannot_mint", "message": "Classic API keys cannot mint"}
    )
    now = datetime.now(UTC)
    with pytest.raises(FishAudioRealtimeRefused) as refused:
        await FishAudioRealtimeProvider().mint(
            KEY, _inputs(), expires_at=now + timedelta(minutes=5), connect_deadline_at=now
        )
    assert (refused.value.status, refused.value.code) == (403, "classic_key_cannot_mint")


# -- what the key can open ---------------------------------------------------------------


async def test_a_key_with_both_scopes_lists_the_model(vendor: _Vendor) -> None:
    vendor.answers["/apikey/self"] = _scoped("agents:read", "tokens:mint", "realtime:write")
    models = await FishAudioRealtimeProvider().list_models(KEY)
    assert [model.name for model in models] == [MODEL]
    assert models[0].provider == "fishaudio"
    assert models[0].capabilities.direct_tools


@pytest.mark.parametrize(
    "answer",
    [
        # Measured 2026-12-17: a Classic key carries every scope but tokens:mint.
        httpx.Response(200, json={"key_type": "classic", "effective_scopes": ["realtime:write"]}),
        _scoped("tokens:mint"),
        httpx.Response(401, json={"code": "invalid"}),
    ],
)
async def test_a_key_that_cannot_open_it_lists_nothing(
    vendor: _Vendor, answer: httpx.Response
) -> None:
    vendor.answers["/apikey/self"] = answer
    assert await FishAudioRealtimeProvider().list_models(KEY) == []


async def test_the_probe_names_the_scopes_a_key_lacks_before_any_session(vendor: _Vendor) -> None:
    vendor.answers["/apikey/self"] = _scoped("agents:read")
    accepted, words = await FishAudioRealtimeProvider().probe(KEY, _inputs(), timeout=5)
    assert not accepted
    assert "tokens:mint" in words and "realtime:write" in words
    assert [request.url.path for request in vendor.requests] == ["/apikey/self"]


# -- the voices --------------------------------------------------------------------------


def _voice(voice_id: str, title: str, languages: list[str]) -> dict[str, Any]:
    return {
        "_id": voice_id,
        "title": title,
        "type": "tts",
        "state": "trained",
        "languages": languages,
        "tags": [],
    }


async def test_the_voices_are_the_persons_own_then_the_vendors_in_lias_languages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    own = _voice("1" * 32, "My clone", ["ja"])
    french = _voice("2" * 32, "Clara", ["fr"])
    korean = _voice("3" * 32, "Minji", ["ko"])
    asked: list[dict[str, Any]] = []

    async def _request(client: Any, api_key: str, method: str, path: str, **kwargs: Any) -> Any:
        asked.append(kwargs["params"])
        mine = kwargs["params"].get("self") is True
        return httpx.Response(200, json={"items": [own] if mine else [french, korean, own]})

    monkeypatch.setattr(fishaudio_realtime, "fish_request", _request)
    listing = await FishAudioRealtimeProvider().list_voices(KEY)
    assert listing.provenance == "discovered"
    # The person's own voice whatever its language; the vendor's in LIA's alone, once.
    assert [(v.name, v.label, v.characteristic) for v in listing.voices] == [
        ("1" * 32, "My clone", "ja"),
        ("2" * 32, "Clara", "fr"),
    ]
    assert asked[0]["self"] is True


async def test_a_library_that_cannot_be_read_offers_no_voice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _down(*args: Any, **kwargs: Any) -> Any:
        raise httpx.ConnectError("down")

    monkeypatch.setattr(fishaudio_realtime, "fish_request", _down)
    listing = await FishAudioRealtimeProvider().list_voices(KEY)
    assert (listing.voices, listing.provenance) == ([], "discovered")
    # Before the connector exists there is no key to read the library with.
    assert (await FishAudioRealtimeProvider().list_voices("")).voices == []
