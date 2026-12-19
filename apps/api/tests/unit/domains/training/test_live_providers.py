"""Every native Live provider is offered without inheriting ordinary agent capabilities."""

from copy import deepcopy
from dataclasses import replace
from typing import Any

import pytest

from src.core.i18n_types import Language
from src.core.training import TrainingFeature
from src.domains.connectors.models import ConnectorType
from src.domains.live import providers as live_providers
from src.domains.live.preferences import LivePreferences
from src.domains.live.providers import (
    ORDINARY_VOICE,
    PROVIDERS,
    AgentSyncing,
    IsolatedAgents,
    LanguageVoice,
    LanguageVoices,
    LiveSetupInputs,
    elevenlabs_isolated,
    fishaudio_isolated,
    served_audio_transport,
)
from src.domains.live.schemas import LiveConnectorSettings
from src.domains.training.live_inputs import input_digest, private_inputs
from src.domains.training.live_offers import (
    assert_language_voices,
    assert_rehearsal_providers,
    names_language_voices,
    rehearses_privately,
    voice_offer,
)
from src.domains.training.live_voice import partner_gender, spoken_setup
from src.domains.training.schemas import AttemptContent, Preparation
from tests.helpers.language_sessions import card, preparation

pytestmark = pytest.mark.unit


def test_every_registered_provider_is_offered_without_a_list() -> None:
    """No provider is named: each one registered carries a rehearsal, and startup agrees."""
    for provider in PROVIDERS.values():
        offer = voice_offer(provider)
        assert offer.qualification == "qualified" and offer.refusal is None
    assert_rehearsal_providers()


def test_every_agent_bound_provider_builds_an_isolated_agent() -> None:
    """A provider whose sessions run on the person's agent rehearses on an empty one."""
    bound = [p for p in PROVIDERS.values() if isinstance(p, AgentSyncing)]
    assert bound, "no agent-bound provider is registered: this test guards nothing"
    assert all(isinstance(p, IsolatedAgents) for p in bound)


class _BoundWithoutIsolation:
    """A provider bound to the person's agent that cannot build an empty one."""

    provider_id = "fixture"

    async def sync_agent(
        self, api_key: str, metadata: dict[str, Any], inputs: LiveSetupInputs
    ) -> dict[str, Any]:
        return metadata


def test_an_agent_bound_provider_without_isolation_is_refused_and_blocks_startup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The one remaining refusal is a missing CAPABILITY, read from the provider itself."""
    provider: Any = _BoundWithoutIsolation()
    assert not rehearses_privately(provider)
    assert voice_offer(provider).refusal == "training_live_unsupported"
    registered: dict[Any, Any] = {**PROVIDERS, "fixture": provider}
    monkeypatch.setattr(live_providers, "PROVIDERS", registered)
    with pytest.raises(ValueError, match="fixture"):
        assert_rehearsal_providers()


def test_every_registered_provider_says_what_voice_a_practised_language_is_spoken_with() -> None:
    """Heard 2026-11-25: a language session inherited the person's everyday voice, and its
    accent. Each provider declares whether its voices carry a language, and startup agrees."""
    bindings = {provider.provider_id: provider.voice_language for provider in PROVIDERS.values()}
    assert bindings == {
        "gemini": "free",
        "openai": "bound",
        "elevenlabs": "bound",
        "fishaudio": "bound",
    }
    for provider in PROVIDERS.values():
        assert names_language_voices(provider)
        # Bound to a language or free of one, every provider names the voice: a character
        # has a gender whatever the language of the voice.
        assert isinstance(provider, LanguageVoices)
    assert_language_voices()


class _BoundWithoutAVoice:
    """A provider whose voices carry a language, and that names none for a practised one."""

    provider_id = "fixture"
    voice_language = "bound"


class _FreeWithoutAVoice:
    """A provider whose voices carry no language, and that names none for a character."""

    provider_id = "genderless"
    voice_language = "free"


class _Undeclared:
    """A provider that does not say how its voices relate to a language."""

    provider_id = "silent"


@pytest.mark.parametrize("provider", [_BoundWithoutAVoice(), _FreeWithoutAVoice(), _Undeclared()])
def test_a_provider_that_leaves_the_voice_unsaid_blocks_startup(
    monkeypatch: pytest.MonkeyPatch, provider: Any
) -> None:
    assert not names_language_voices(provider)
    registered: dict[Any, Any] = {**PROVIDERS, "fixture": provider}
    monkeypatch.setattr(live_providers, "PROVIDERS", registered)
    with pytest.raises(ValueError, match=provider.provider_id):
        assert_language_voices()


class _Asked:
    """A provider double recording what it was asked, answering one voice."""

    voice_language = "bound"

    def __init__(self, answer: LanguageVoice) -> None:
        self.answer = answer
        self.asked: list[tuple[str, str, str, str | None]] = []

    async def language_voice(
        self, api_key: str, inputs: LiveSetupInputs, variant: str, gender: str | None
    ) -> LanguageVoice:
        self.asked.append((api_key, inputs.voice, variant, gender))
        return self.answer


class _AskedAgentBound(_Asked):
    """The same, on a provider whose sessions run on an agent it builds."""

    async def create_isolated_agent(self, *args: Any, **kwargs: Any) -> str:
        raise AssertionError("not built here")

    async def refresh_isolated_agent(self, *args: Any, **kwargs: Any) -> None:
        raise AssertionError("not built here")

    async def checked_isolated_agent(self, *args: Any, **kwargs: Any) -> None:
        raise AssertionError("not built here")


def _session(**practised: Any) -> AttemptContent:
    """A language session on a catalogue situation, its card naming a woman as the partner."""
    return AttemptContent(preparation=preparation(**practised), card=card(partner_gender="female"))


def _theatre() -> AttemptContent:
    return AttemptContent(preparation=Preparation(title="Fiction", goal="Discuss a fictional task"))


def _rehearsal_inputs() -> LiveSetupInputs:
    return LiveSetupInputs(
        model="fixture-model",
        voice="everyday-voice",
        thinking_level=None,
        system_instruction="Play a ticket clerk.",
        tool_declaration=None,
        preferences=LivePreferences(),
        trigger_tokens=25_000,
        target_tokens=8_000,
        resumable=False,
    )


async def test_a_language_session_takes_the_voice_its_provider_names() -> None:
    """A provider whose session names its voice opens in the one of the practised language."""
    provider: Any = _Asked(LanguageVoice(voice="voice-of-mexico", native=True))
    practised = _session(language="es", variant="es-MX")

    inputs, spoken = await spoken_setup(provider, "key", _rehearsal_inputs(), practised)

    # The provider is told the variant AND the gender of the character the card invented.
    assert provider.asked == [("key", "everyday-voice", "es-MX", "female")]
    assert inputs.voice == "voice-of-mexico" and spoken.native
    # Nothing else of the setup moved: the digest differs by the voice alone.
    assert replace(inputs, voice="everyday-voice") == _rehearsal_inputs()


async def test_an_agent_bound_session_keeps_its_setup_and_hands_the_voice_to_its_agent() -> None:
    provider: Any = _AskedAgentBound(LanguageVoice(voice="voice-of-mexico", native=True))
    practised = _session(language="es", variant="es-MX")

    inputs, spoken = await spoken_setup(provider, "key", _rehearsal_inputs(), practised)

    assert inputs == _rehearsal_inputs()
    assert spoken == LanguageVoice(voice="voice-of-mexico", native=True)


@pytest.mark.parametrize(
    "answer", [LanguageVoice(voice=None, native=True), LanguageVoice(voice=None, native=False)]
)
async def test_a_voice_kept_leaves_the_setup_as_it_was_and_says_whether_it_is_native(
    answer: LanguageVoice,
) -> None:
    provider: Any = _Asked(answer)

    inputs, spoken = await spoken_setup(
        provider, "key", _rehearsal_inputs(), _session(language="it", variant="it-IT")
    )

    assert inputs == _rehearsal_inputs() and spoken == answer


async def test_a_theatre_rehearsal_asks_no_provider_for_a_voice() -> None:
    """Outside a practised language the person's own voice speaks: nobody is asked."""
    provider: Any = _Asked(LanguageVoice(voice="never", native=False))

    inputs, spoken = await spoken_setup(provider, "key", _rehearsal_inputs(), _theatre())

    assert provider.asked == [] and inputs == _rehearsal_inputs() and spoken == ORDINARY_VOICE


async def test_a_provider_whose_voices_carry_no_language_still_plays_the_character() -> None:
    """No voice has a language there, every voice has a gender: a keeper of the quarter, a
    man, is not heard in the woman's voice the person chose for their own sessions."""
    free = PROVIDERS[ConnectorType.GEMINI_LIVE]
    assert free.voice_language == "free"
    everyday = replace(_rehearsal_inputs(), voice="Kore")
    clerk = AttemptContent(
        preparation=preparation(
            language="es",
            variant="es-ES",
            activity="encounter",
            npc="keeper.station",
            situation=None,
        )
    )
    barista = AttemptContent(
        preparation=preparation(
            language="es", variant="es-ES", activity="encounter", npc="keeper.cafe", situation=None
        )
    )

    played, spoken = await spoken_setup(free, "key", everyday, clerk)
    kept, _ = await spoken_setup(free, "key", everyday, barista)

    assert played.voice == "Puck" and spoken.native
    assert replace(played, voice="Kore") == everyday
    assert kept == everyday


def test_the_played_character_declares_its_gender_where_one_is_known() -> None:
    """A keeper of the quarter by the catalogue, an invented partner by its card; a card
    written before the gender was asked, and a Theatre rehearsal, declare none."""
    encounter = AttemptContent(
        preparation=preparation(activity="encounter", npc="keeper.bookshop", situation=None),
        # The catalogue speaks for a character of the quarter, whatever a card says.
        card=card(partner_gender="male"),
    )
    older = AttemptContent(preparation=preparation(), card=card())

    assert partner_gender(encounter) == "female"
    assert partner_gender(_session()) == "female"
    assert partner_gender(older) is None
    assert partner_gender(AttemptContent(preparation=preparation())) is None
    assert partner_gender(_theatre()) is None


@pytest.mark.parametrize("requested", ["websocket", "webrtc"])
def test_the_rehearsal_wire_is_the_one_the_provider_declares(requested: str) -> None:
    """The device's wish where the provider speaks it, its own wire everywhere else."""
    for provider in PROVIDERS.values():
        wire = served_audio_transport(provider, "webrtc" if requested == "webrtc" else "websocket")
        assert wire in provider.audio_transports
        if requested in provider.audio_transports:
            assert wire == requested


def test_private_offer_digest_covers_context_voice_and_preferences() -> None:
    """A delayed SDP cannot silently use new private words or new portal preferences."""
    inputs = private_inputs(
        LiveConnectorSettings(
            model="gpt-live-1",
            voice="bossa",
            thinking_level=None,
            idle_timeout_seconds=0,
            session_max_minutes=0,
        ),
        LivePreferences(),
        AttemptContent(preparation=Preparation(title="Fiction", goal="Discuss a fictional task")),
        TrainingFeature.THEATRE,
        "en",
    )
    assert inputs.tool_declaration is None and inputs.direct_tools == () and not inputs.resumable
    for other in (
        replace(inputs, voice="quartz"),
        replace(inputs, system_instruction=inputs.system_instruction + "Changed"),
        replace(inputs, preferences=LivePreferences(interruptions=False)),
    ):
        assert input_digest(inputs) != input_digest(other)


def test_elevenlabs_isolated_agent_copies_only_sound_and_model() -> None:
    """The ordinary agent may hold arbitrary tools, private knowledge and phone callbacks."""
    source = {
        "conversation_config": {
            "agent": {
                "first_message": "PRIVATE",
                "prompt": {
                    "prompt": "PRIVATE",
                    "llm": "model",
                    "tool_ids": ["tool"],
                    "knowledge_base": [{"id": "document"}],
                    "native_mcp_server_ids": ["mcp"],
                },
            },
            "tts": {
                "voice_id": "voice",
                "model_id": "tts",
                "pronunciation_dictionary_locators": ["private"],
            },
        },
        "platform_settings": {
            "data_collection": {"private": {}},
            "workspace_overrides": {
                "webhooks": {"post_call_webhook_id": "phone"},
            },
        },
        "procedures": ["procedure"],
        "workflow": {"edges": {"edge": {}}},
    }
    before = deepcopy(source)
    body = elevenlabs_isolated.isolated_agent_config(source, "Synthetic resource")
    assert source == before
    assert elevenlabs_isolated.is_isolated(body)
    assert "PRIVATE" not in str(body) and "document" not in str(body)
    assert "pronunciation_dictionary_locators" not in str(body)
    assert "'llm': 'model'" in str(body) and "'voice_id': 'voice'" in str(body)


def _elevenlabs_source(language: str, model: str) -> dict[str, Any]:
    """The person's ElevenLabs agent: its engine language and its voice model."""
    return {
        "conversation_config": {
            "agent": {"language": language, "prompt": {"prompt": "PRIVATE", "llm": "model"}},
            "tts": {"voice_id": "voice", "model_id": model},
        }
    }


def _spoken(body: dict[str, Any]) -> tuple[object, object]:
    """The language an ElevenLabs body makes the agent speak, and the voice model."""
    config = body["conversation_config"]
    return config["agent"].get("language"), config["tts"].get("model_id")


@pytest.mark.parametrize(
    ("language", "spoken"),
    [(None, "fr"), ("en", "en"), ("fr", "fr"), ("zh-CN", "zh"), ("de", "de")],
)
def test_the_empty_elevenlabs_agent_speaks_the_rehearsal_language(
    language: Language | None, spoken: str
) -> None:
    """Production 2026-11-20: a French agent refused every English session. The empty
    agent is LIA's: it speaks the session's language, the person's own when none is set."""
    source = _elevenlabs_source("fr", "eleven_v4_turbo")
    body = elevenlabs_isolated.isolated_agent_config(source, "Fixture", language=language)
    assert _spoken(body) == (spoken, "eleven_v4_turbo")
    assert source["conversation_config"]["agent"]["language"] == "fr"


@pytest.mark.parametrize(
    ("model", "language", "written"),
    [
        ("eleven_flash_v2", "fr", "eleven_flash_v2_5"),
        ("eleven_turbo_v2", "zh-CN", "eleven_turbo_v2_5"),
        ("eleven_flash_v2", "en", "eleven_flash_v2"),
        ("eleven_flash_v2", None, "eleven_flash_v2"),
        ("eleven_flash_v2_5", "fr", "eleven_flash_v2_5"),
        ("eleven_multilingual_v2", "it", "eleven_multilingual_v2"),
    ],
)
def test_an_english_only_voice_model_takes_its_multilingual_sibling_for_another_language(
    model: str, language: Language | None, written: str
) -> None:
    """An English-only model cannot speak another language (vendor documentation): the
    empty agent takes the v2.5 model of the same family, as the vendor's own portal does."""
    body = elevenlabs_isolated.isolated_agent_config(
        _elevenlabs_source("en", model), "Fixture", language=language
    )
    assert _spoken(body)[1] == written


@pytest.mark.parametrize(
    "branch,field,value",
    [
        ("prompt", "tools", [{"type": "client"}]),
        ("prompt", "knowledge_base", [{"id": "private"}]),
        ("prompt", "built_in_tools", {"transfer_to_number": {"type": "system"}}),
        ("prompt", "native_mcp_server_ids", ["mcp"]),
        ("platform", "data_collection", {"private": {}}),
        ("platform", "app_connectors", {"enabled": True}),
        (
            "platform",
            "conversation_initiation_client_data_webhook",
            {"url": "https://example.test"},
        ),
        ("platform", "workspace_overrides", {"webhooks": {"post_call_webhook_id": "phone"}}),
        ("root", "procedures", [{"id": "procedure"}]),
        ("root", "workflow", {"nodes": {"agent": {"type": "agent"}}}),
    ],
)
def test_a_drifted_elevenlabs_agent_is_refused(branch: str, field: str, value: object) -> None:
    """Portal edits never silently attach capabilities to the next private connection."""
    body: dict[str, Any] = elevenlabs_isolated.isolated_agent_config({}, "Fixture")
    if branch == "prompt":
        body["conversation_config"]["agent"]["prompt"][field] = value
    elif branch == "platform":
        body["platform_settings"][field] = value
    else:
        body[field] = value
    assert not elevenlabs_isolated.is_isolated(body)


#: A Fish Audio agent's running configuration, every capability in use.
_FISH_SOURCE: dict[str, Any] = {
    "prompt": {
        "system_prompt": "PRIVATE ORDINARY PROMPT",
        "first_message_mode": "fixed",
        "first_message": "PRIVATE GREETING",
    },
    "voice": {
        "voice_id": "voice-1",
        "speaking_language": "fr",
        "engine": "live3",
        "tts_model": "s2.1-pro",
        "pronunciation_dictionary_ids": ["private-dictionary"],
        "background_sound": {"preset": "custom", "custom_asset_id": "private-asset"},
    },
    "asr": {"model": "deepgram:nova-3", "multilingual": False, "keyterms": ["PRIVATE NAME"]},
    "conversation": {
        "response_wait_ms": 900,
        "response_max_wait_ms": None,
        "interruptible": True,
        "record_audio": True,
        "reengage_enabled": True,
        "transfer_destinations": [{"number": "PRIVATE NUMBER"}],
        "interruption_ignore_phrases": ["PRIVATE PHRASE"],
        "timezone": "Europe/Paris",
    },
    "llm": {"model": "openai/gpt-6.1-terra-fast", "custom": {"url": "https://private.invalid"}},
    "tools": {"enabled": True, "tool_ids": ["send_to_lia"], "system_tools": {"hang_up_call": True}},
    "webhooks": {"post_call": [{"url": "https://private.invalid/hook"}]},
    "knowledge_base": {"enabled": True, "knowledge_source_ids": ["private-source"]},
    "analysis": {"summary": {"enabled": True}, "data_fields": [{"name": "x"}], "criteria": []},
    "variables": {"defaults": {"name": "PRIVATE"}},
}


def test_fishaudio_isolated_agent_copies_only_sound_hearing_turns_and_model() -> None:
    """Nothing that could act, retrieve, report, record or remember leaves the person's agent."""
    before = deepcopy(_FISH_SOURCE)
    config = fishaudio_isolated.isolated_agent_config(_FISH_SOURCE)
    assert _FISH_SOURCE == before
    assert fishaudio_isolated.is_isolated(config)
    text = str(config)
    for private in ("PRIVATE", "private-", "send_to_lia", "Europe/Paris"):
        assert private not in text
    assert config["voice"]["voice_id"] == "voice-1" and config["voice"]["engine"] == "live3"
    assert config["asr"] == {"model": "deepgram:nova-3", "multilingual": False, "keyterms": []}
    assert config["conversation"]["response_wait_ms"] == 900
    # A null states nothing: it is not sent, the vendor keeps its automatic value.
    assert "response_max_wait_ms" not in config["conversation"]
    assert config["llm"] == {"model": "openai/gpt-6.1-terra-fast"}
    assert config["prompt"] == {"system_prompt": "", "first_message_mode": "off"}


@pytest.mark.parametrize(
    ("language", "strict", "spoken"),
    [
        (None, True, "fr"),
        ("en", True, "en"),
        ("zh-CN", False, "zh"),
        ("en", None, "en"),
    ],
)
def test_the_empty_fishaudio_agent_speaks_the_rehearsal_language_and_keeps_the_hearing_switch(
    language: Language | None, strict: bool | None, spoken: str
) -> None:
    """The engine speaks the session's language. ``strict_language`` is the vendor's SWITCH
    (its schema, and every configuration read 2026-11-25), never a language code: it is
    copied as it is, and holds the recognition to the language the empty agent speaks."""
    source = deepcopy(_FISH_SOURCE)
    if strict is not None:
        source["asr"]["strict_language"] = strict
    config = fishaudio_isolated.isolated_agent_config(source, language=language)
    assert config["voice"]["speaking_language"] == spoken
    assert config["asr"].get("strict_language") is strict
    assert source["voice"]["speaking_language"] == "fr"


@pytest.mark.parametrize(
    ("voice", "written", "speed"),
    [(None, "voice-1", 1.3), ("voice-of-the-language", "voice-of-the-language", 1.0)],
)
def test_the_empty_fishaudio_agent_speaks_in_the_voice_the_rehearsal_names(
    voice: str | None, written: str, speed: float
) -> None:
    """A voice is bound to its language (heard 2026-11-25): a language session names the
    one it speaks with, at the vendor's neutral pace; none named keeps the person's sound."""
    source = deepcopy(_FISH_SOURCE)
    source["voice"]["speed"] = 1.3
    config = fishaudio_isolated.isolated_agent_config(source, language="es", voice=voice)
    assert (config["voice"]["voice_id"], config["voice"]["speed"]) == (written, speed)
    assert source["voice"]["voice_id"] == "voice-1"


def test_fishaudio_isolated_agent_without_a_platform_model_keeps_the_vendor_default() -> None:
    """No model named: no ``llm`` section, the vendor's own default runs."""
    assert "llm" not in fishaudio_isolated.isolated_agent_config({})


@pytest.mark.parametrize(
    ("stated", "written"),
    [
        ("realtime", "realtime"),
        ("pipeline", "pipeline"),
        (None, "pipeline"),
        ("a-mode-the-vendor-never-documented", "pipeline"),
    ],
)
def test_the_empty_fishaudio_agent_runs_on_the_mode_of_the_persons_agent(
    stated: str | None, written: str
) -> None:
    """A realtime agent rehearses on its speech-to-speech model (docs.fish.audio « Realtime
    mode », read 2026-12-17). The mode is always STATED: a refresh is merged into the empty
    agent's draft, so an unsaid one would keep the realtime mode an earlier refresh wrote
    after the person's agent went back to its pipeline."""
    source = deepcopy(_FISH_SOURCE)
    if stated is not None:
        source["mode"] = stated
    config = fishaudio_isolated.isolated_agent_config(source)
    assert config["mode"] == written
    assert fishaudio_isolated.is_isolated(config)


@pytest.mark.parametrize(
    "path,value",
    [
        (("prompt", "system_prompt"), "words"),
        (("prompt", "first_message_mode"), "fixed"),
        (("tools", "tool_ids"), ["tool"]),
        (("tools", "system_tools", "hang_up_call"), True),
        (("webhooks", "post_call"), [{"url": "https://example.test"}]),
        (("webhooks", "conversation_init"), {"url": "https://example.test"}),
        (("knowledge_base", "knowledge_source_ids"), ["source"]),
        (("analysis", "summary", "enabled"), True),
        (("analysis", "data_fields"), [{"name": "x"}]),
        (("analysis", "criteria"), [{"name": "x"}]),
        (("llm", "custom"), {"url": "https://example.test"}),
        (("conversation", "record_audio"), True),
        (("conversation", "transfer_destinations"), [{"number": "x"}]),
        (("conversation", "reengage_enabled"), True),
        (("variables", "defaults"), {"name": "x"}),
    ],
)
def test_a_drifted_fishaudio_agent_is_refused(path: tuple[str, ...], value: object) -> None:
    """A version the portal changed never carries the next private connection."""
    config: dict[str, Any] = deepcopy(fishaudio_isolated.isolated_agent_config(_FISH_SOURCE))
    node = config
    for key in path[:-1]:
        node = node.setdefault(key, {})
    node[path[-1]] = value
    assert not fishaudio_isolated.is_isolated(config)


def test_a_fishaudio_agent_that_states_no_recording_choice_is_refused() -> None:
    """Recording is the vendor's default: only an explicit « no » is isolated."""
    config: dict[str, Any] = deepcopy(fishaudio_isolated.isolated_agent_config(_FISH_SOURCE))
    del config["conversation"]["record_audio"]
    assert not fishaudio_isolated.is_isolated(config)
