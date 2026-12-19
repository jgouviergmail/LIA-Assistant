"""What GPT-Live's provider sends, mints, exchanges and probes — without the network (wave 2 A9)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from src.core.constants import (
    LANGUAGE_VARIANTS,
    OPENAI_LIVE_DEFAULT_MODEL,
    OPENAI_LIVE_SAMPLE_RATE,
)
from src.core.training import VoiceGender
from src.domains.live.preferences import LivePreferences
from src.domains.live.providers import PROVIDERS, OfferExchanging, provider_by_id
from src.domains.live.providers.openai_live import OPENAI_LIVE_VOICES, OpenAiLiveProvider
from src.domains.live.providers.openai_live_socket import OpenAiLiveRefused
from src.domains.live.providers.openai_voices import OPENAI_VOICE_TABLE, voice_for_variant
from src.domains.live.providers.protocol import LanguageVoice, LanguageVoices, LiveSetupInputs

pytestmark = pytest.mark.unit

MODULE = "src.domains.live.providers.openai_live"
NOW = datetime.now(UTC)


def _inputs(**overrides: object) -> LiveSetupInputs:
    base: dict[str, object] = {
        "model": OPENAI_LIVE_DEFAULT_MODEL,
        "voice": "quartz",
        "thinking_level": None,
        "system_instruction": "You are LIA's voice.",
        "tool_declaration": {"name": "send_to_lia"},
        "preferences": LivePreferences(),
        "trigger_tokens": 25_000,
        "target_tokens": 8_000,
    }
    base.update(overrides)
    return LiveSetupInputs(**base)  # type: ignore[arg-type]


def _mock_client(handler):  # type: ignore[no-untyped-def]
    """An httpx client on a MockTransport, in place of the listing module's seam."""
    return httpx.AsyncClient(
        base_url="https://api.openai.com/v1", transport=httpx.MockTransport(handler)
    )


def test_the_provider_is_registered_as_an_offer_connection_with_native_delegation() -> None:
    provider = provider_by_id("openai")
    assert isinstance(provider, OpenAiLiveProvider)
    assert PROVIDERS[provider.connector_type] is provider
    assert provider.connection == "offer"
    assert provider.delegation_wire == "native"
    assert isinstance(provider, OfferExchanging)
    # Gemini stays what it was: the browser opens the socket itself, the model calls a function.
    gemini = provider_by_id("gemini")
    assert gemini is not None and gemini.connection == "token" and gemini.delegation_wire == "tool"


def test_setup_is_the_documented_session_with_client_delegation_and_no_format() -> None:
    # Documented 2026-09-19: over WebRTC the audio format is negotiated in the
    # SDP (« omit audio.format »), and the delegation is the model's own act —
    # no function declaration travels.
    setup = OpenAiLiveProvider().build_setup(_inputs())
    assert setup == {
        "model": OPENAI_LIVE_DEFAULT_MODEL,
        "instructions": "You are LIA's voice.",
        "delegation": {"type": "client"},
        "audio": {"output": {"voice": "quartz"}},
    }


def test_capabilities_say_what_the_family_cannot_do() -> None:
    row = OpenAiLiveProvider().capabilities_of(OPENAI_LIVE_DEFAULT_MODEL)
    assert row.async_delegation is True
    assert row.delivery_scheduling is False
    assert row.reports_idle is False
    assert row.cancels_on_interruption is False
    assert row.configurable_vad is False
    assert row.resumes is False
    assert row.thinking is False
    assert OpenAiLiveProvider().thinking_levels_of(OPENAI_LIVE_DEFAULT_MODEL) == ()


async def test_voices_are_the_documented_ones_with_their_provenance() -> None:
    """The vendor's table, read on 2026-12-18: 38 voices, each with a language (28 probed 11-25)."""
    provider = OpenAiLiveProvider()
    listing = await provider.list_voices("")
    assert listing.provider == "openai"
    assert listing.provenance == "published"
    assert [v.name for v in listing.voices] == [name for name, _ in OPENAI_LIVE_VOICES]
    assert len(listing.voices) == 38
    described = {voice.name: voice.characteristic for voice in listing.voices}
    assert described["quartz"] == "Australian English, feminine"
    assert described["luciernaga"] == "Mexican Spanish, feminine"
    assert described["nuri"] == "German, feminine"
    # The ten of 2026-12-18, each with the language and region the vendor declares.
    assert described["yomna"] == "Egyptian Arabic, feminine"
    assert described["aabha"] == "Indian English, feminine"
    assert described["lino"] == "Spain Spanish, masculine"
    assert described["sandeul"] == "Korean, masculine"
    assert described["tanyang"] == "Mandarin Chinese, masculine"
    assert described["yaz"] == "Turkish, feminine"
    assert provider.knows_voice("quartz") and not provider.knows_voice("marin")
    assert provider.sample_rate == OPENAI_LIVE_SAMPLE_RATE


def test_the_provider_declares_that_its_voices_carry_a_language() -> None:
    provider = OpenAiLiveProvider()
    assert provider.voice_language == "bound"
    assert isinstance(provider, LanguageVoices)


@pytest.mark.parametrize(
    ("ordinary", "variant", "voice", "native"),
    [
        # A voice of another language gives way to the vendor's first one of the variant.
        ("bossa", "es-MX", "luciernaga", True),
        ("bossa", "de-DE", "nuri", True),
        ("bossa", "fr-FR", "brise", True),
        ("bossa", "en-GB", "halo", True),
        ("bossa", "en-US", "gleam", True),
        # A voice of Spain since 2026-12-18: the vendor's first one of the region.
        ("bossa", "es-ES", "senda", True),
        ("bossa", "zh-CN", "bailin", True),
        # A voice of the right language but another region gives way too.
        ("compas", "es-MX", "luciernaga", True),
        ("gleam", "en-GB", "halo", True),
        # The person's own voice stays wherever the vendor declares it for the variant.
        ("destello", "es-MX", None, True),
        ("compas", "es-ES", "senda", True),
        ("senda", "es-ES", None, True),
        ("tanyang", "zh-CN", None, True),
        ("sillage", "fr-CA", None, True),
        ("gleam", "en-US", None, True),
        ("delta", "en-US", None, True),
        ("juni", "de-DE", None, True),
        # No voice of the language at this vendor: the ordinary one, said as not native.
        ("bossa", "it-IT", None, False),
    ],
)
async def test_a_practised_language_is_spoken_in_a_voice_the_vendor_declares_for_it(
    ordinary: str, variant: str, voice: str | None, native: bool
) -> None:
    """Heard on 2026-11-25: a voice of another language speaks the practised one with its accent."""
    spoken = await OpenAiLiveProvider().language_voice("", _inputs(voice=ordinary), variant, None)
    assert (spoken.voice, spoken.native) == (voice, native)
    # What is named is a voice the provider serves.
    assert voice is None or OpenAiLiveProvider().knows_voice(voice)


@pytest.mark.parametrize(
    ("ordinary", "variant", "gender", "voice"),
    [
        # A voice of another language: the vendor's first of the variant AND of the gender.
        ("bossa", "de-DE", "female", "nuri"),
        ("bossa", "de-DE", "male", "flitz"),
        ("bossa", "fr-FR", "male", "sillage"),
        ("bossa", "es-MX", "male", "destello"),
        ("bossa", "en-GB", "male", "vesper"),
        ("bossa", "en-US", "male", "meridian"),
        # The person's own voice of the language gives way when it is of the other gender.
        ("sillage", "fr-FR", "female", "brise"),
        ("nuri", "de-DE", "male", "flitz"),
        ("luciernaga", "es-MX", "male", "destello"),
        # ... and stays when it is of the character's.
        ("sillage", "fr-FR", "male", None),
        ("juni", "de-DE", "female", None),
        ("destello", "es-MX", "male", None),
        # The voices of Spain, by the character's gender (2026-12-18).
        ("bossa", "es-ES", "female", "senda"),
        ("bossa", "es-ES", "male", "lino"),
        ("bossa", "zh-CN", "male", "tanyang"),
    ],
)
async def test_a_character_is_heard_in_a_voice_of_its_own_gender(
    ordinary: str, variant: str, gender: VoiceGender, voice: str | None
) -> None:
    """Heard on 2026-11-25: a woman of the quarter spoke in a man's voice."""
    provider = OpenAiLiveProvider()
    spoken = await provider.language_voice("", _inputs(voice=ordinary), variant, gender)
    assert (spoken.voice, spoken.native) == (voice, True)
    heard = spoken.voice or ordinary
    assert {row.name: row.gender for row in OPENAI_VOICE_TABLE}[heard] == gender


def test_every_practised_variant_has_a_voice_of_each_gender_where_it_has_one() -> None:
    """Whatever the vendor declares for a variant, a character of either gender finds its voice."""
    variants = [variant for declared in LANGUAGE_VARIANTS.values() for variant in declared]
    genders = {row.name: row.gender for row in OPENAI_VOICE_TABLE}
    answered = 0
    for variant in variants:
        for gender in ("female", "male"):
            spoken = voice_for_variant("bossa", variant, gender)
            if spoken.native:
                assert spoken.voice is not None and genders[spoken.voice] == gender, variant
                answered += 1
    assert answered, "no variant is answered: this test guards nothing"


def test_every_practised_variant_is_answered_by_a_served_voice_or_said_not_native() -> None:
    """A variant added to LIA names a voice the provider serves, or says it has none."""
    provider = OpenAiLiveProvider()
    variants = [variant for declared in LANGUAGE_VARIANTS.values() for variant in declared]
    assert variants, "no variant is declared: this test guards nothing"
    for variant in variants:
        # « bossa » is Portuguese: no practised variant keeps it as its own.
        spoken = voice_for_variant("bossa", variant, None)
        if spoken.native:
            assert spoken.voice is not None and provider.knows_voice(spoken.voice), variant
        else:
            assert spoken.voice is None, variant
    assert voice_for_variant("bossa", "xx-XX", None) == LanguageVoice(voice=None, native=False)


async def test_listing_names_every_conversational_live_model_with_its_capabilities() -> None:
    with patch(f"{MODULE}.list_live_model_names", AsyncMock(return_value=["gpt-live-1"])):
        models = await OpenAiLiveProvider().list_models("sk-test")
    assert [m.name for m in models] == ["gpt-live-1"]
    assert models[0].provider == "openai"
    assert models[0].thinking_levels == []
    assert models[0].capabilities.configurable_vad is False


async def test_mint_is_lias_own_single_use_nonce_locked_to_the_deadlines() -> None:
    # No ephemeral token exists for GPT-Live (documented): the credential is a
    # nonce the browser hands back with its offer, and two mints never collide.
    provider = OpenAiLiveProvider()
    first = await provider.mint(
        "sk-test", _inputs(), expires_at=NOW + timedelta(minutes=10), connect_deadline_at=NOW
    )
    second = await provider.mint(
        "sk-test", _inputs(), expires_at=NOW + timedelta(minutes=10), connect_deadline_at=NOW
    )
    assert first.name != second.name and len(first.name) >= 32
    assert first.expires_at == NOW + timedelta(minutes=10)
    assert first.connect_deadline_at == NOW


async def test_exchange_offer_posts_the_session_and_the_sdp_on_the_persons_key() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            201,
            json={
                "session": {"id": "live_1"},
                "transport": {"type": "webrtc", "sdp": "v=0 answer"},
            },
        )

    with patch(f"{MODULE}.http_client", lambda **_: _mock_client(handler)):
        answer = await OpenAiLiveProvider().exchange_offer(
            "sk-test", _inputs(), "v=0 offer", timeout=5
        )
    assert answer == "v=0 answer"
    assert seen["url"] == "https://api.openai.com/v1/live/sessions"
    assert seen["auth"] == "Bearer sk-test"
    assert seen["body"] == {
        "session": OpenAiLiveProvider().build_setup(_inputs()),
        "transport": {"type": "webrtc", "sdp": "v=0 offer"},
    }


async def test_exchange_offer_reports_the_providers_own_refusal() -> None:
    def refused(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403, json={"error": {"code": "forbidden", "message": "Voice session access denied."}}
        )

    with (
        patch(f"{MODULE}.http_client", lambda **_: _mock_client(refused)),
        pytest.raises(OpenAiLiveRefused) as caught,
    ):
        await OpenAiLiveProvider().exchange_offer("sk-test", _inputs(), "v=0 offer", timeout=5)
    assert caught.value.code == "forbidden"
    assert "denied" in caught.value.message


async def test_exchange_offer_refuses_an_answer_without_sdp() -> None:
    def empty(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(201, json={"session": {"id": "live_1"}})

    with (
        patch(f"{MODULE}.http_client", lambda **_: _mock_client(empty)),
        pytest.raises(OpenAiLiveRefused) as caught,
    ):
        await OpenAiLiveProvider().exchange_offer("sk-test", _inputs(), "v=0 offer", timeout=5)
    assert caught.value.code == "no_answer"


class _FakeSocket:
    """An `OpenAiLiveSocket` that answers the scripted verdict and records what it was sent."""

    instances: list[_FakeSocket] = []

    def __init__(self, api_key: str, *, timeout: float) -> None:
        self.api_key = api_key
        self.timeout = timeout
        self.started: dict[str, object] | None = None
        self.closed = False
        _FakeSocket.instances.append(self)

    async def __aenter__(self) -> _FakeSocket:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        return None

    async def start(self, session_config: dict[str, object]) -> dict[str, object]:
        self.started = session_config
        verdict = _FakeSocket.verdict
        if isinstance(verdict, Exception):
            raise verdict
        return {"id": "live_1"}

    async def close(self) -> None:
        self.closed = True

    verdict: object = None


async def test_probe_opens_the_real_session_with_the_pcm_format_and_closes_it() -> None:
    # The provider judges model AND voice at start (measured 2026-09-19: an
    # unknown voice answers `forbidden` before any `session.started`).
    _FakeSocket.instances.clear()
    _FakeSocket.verdict = None
    with patch(f"{MODULE}.OpenAiLiveSocket", _FakeSocket):
        accepted, detail = await OpenAiLiveProvider().probe("sk-test", _inputs(), timeout=7)
    assert (accepted, detail) == (True, "ok")
    socket = _FakeSocket.instances[0]
    assert socket.timeout == 7 and socket.closed
    assert socket.started is not None
    assert socket.started["audio"] == {
        "format": {"type": "audio/pcm", "rate": OPENAI_LIVE_SAMPLE_RATE},
        "output": {"voice": "quartz"},
    }
    assert socket.started["delegation"] == {"type": "client"}


async def test_probe_reports_a_refusal_in_the_providers_words() -> None:
    _FakeSocket.verdict = OpenAiLiveRefused("invalid_model", "Model x is not supported")
    with patch(f"{MODULE}.OpenAiLiveSocket", _FakeSocket):
        accepted, detail = await OpenAiLiveProvider().probe("sk-test", _inputs(), timeout=7)
    assert accepted is False and detail == "invalid_model: Model x is not supported"
    _FakeSocket.verdict = TimeoutError()
    with patch(f"{MODULE}.OpenAiLiveSocket", _FakeSocket):
        accepted, detail = await OpenAiLiveProvider().probe("sk-test", _inputs(), timeout=7)
    assert accepted is False and "in time" in detail


async def test_sample_voice_is_a_live_utterance_trimmed_of_its_silence() -> None:
    # The speech endpoint does not serve these voices (measured): the sample
    # is the live model speaking, and the continuous stream's silence is cut.
    _FakeSocket.instances.clear()
    _FakeSocket.verdict = None
    audible = (b"\x10\x27" * 240) + (b"\xf0\xd8" * 240)  # 10 000 / -10 000
    pcm = bytes(48_000) + audible + bytes(48_000)  # 1 s of silence on each side

    async def fake_utterance(_events, greeting, *, max_seconds):  # type: ignore[no-untyped-def]
        assert 'say exactly "Hello, I am LIA."' in greeting
        assert max_seconds > 0
        return pcm

    with (
        patch(f"{MODULE}.OpenAiLiveSocket", _FakeSocket),
        patch(f"{MODULE}.sample_utterance", fake_utterance),
    ):
        out = await OpenAiLiveProvider().sample_voice("sk-test", "quartz", "Hello, I am LIA.")
    assert len(out) < len(pcm) and audible in out
    socket = _FakeSocket.instances[0]
    assert socket.started is not None
    assert socket.started["model"] == OPENAI_LIVE_DEFAULT_MODEL
    assert socket.started["audio"]["output"] == {"voice": "quartz"}
    assert socket.closed


async def test_sample_voice_refuses_a_silent_stream() -> None:
    _FakeSocket.verdict = None

    async def silent(_events, _greeting, *, max_seconds):  # type: ignore[no-untyped-def]
        return bytes(9600)

    with (
        patch(f"{MODULE}.OpenAiLiveSocket", _FakeSocket),
        patch(f"{MODULE}.sample_utterance", silent),
        pytest.raises(ValueError, match="no audio"),
    ):
        await OpenAiLiveProvider().sample_voice("sk-test", "quartz", "Hello")


async def test_the_native_voice_is_offered_no_cue() -> None:
    """Native audio: the delivery is said in words, read without the network (ADR-373)."""
    from src.domains.voice.expressive_cues import NO_CUES

    assert await OpenAiLiveProvider().expression_dialect("k", "any-live-model") is NO_CUES
