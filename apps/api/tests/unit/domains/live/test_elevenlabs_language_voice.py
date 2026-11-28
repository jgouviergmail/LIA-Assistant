"""An ElevenLabs rehearsal speaks a practised language in a voice the vendor declares for it.

« The accent used when generating audio comes from the voice that you use » (the
vendor, read 2026-11-25). The library rows below carry the fields the real
listing served that day: ``labels.language`` (the language a voice was made in),
``category`` (``premade`` for the vendor's own) and ``verified_languages`` (a
language, a locale).
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

import httpx
import pytest

from src.core.constants import LIVE_PORTAL_VOICE, VOICE_AGENT_NEUTRAL_SPEED
from src.core.training import VoiceGender
from src.domains.live.preferences import LivePreferences
from src.domains.live.providers import LiveSetupInputs, elevenlabs_isolated
from src.domains.live.providers.elevenlabs_live import ElevenLabsLiveProvider
from src.domains.live.providers.elevenlabs_voices import voice_for_variant
from src.domains.live.providers.protocol import LanguageVoice, LanguageVoices
from src.domains.telephony.client import ElevenLabsAgentsClient, ElevenLabsAgentsError

pytestmark = pytest.mark.unit

OWN = "voice-theo"


def _voice(
    voice_id: str,
    *,
    native: str,
    accent: str | None = None,
    verified: tuple[tuple[str, str | None, str | None], ...] = (),
    category: str = "professional",
    gender: str = "male",
) -> dict[str, Any]:
    """A library row: its native language, accent and gender, and each (language, locale,
    accent) it was verified in — the fields the real listing served on 2026-11-25."""
    return {
        "voice_id": voice_id,
        "name": voice_id,
        "category": category,
        "labels": {"language": native, "accent": accent, "gender": gender},
        "verified_languages": [
            {"language": language, "locale": locale, "accent": spoken, "model_id": "eleven_v4"}
            for language, locale, spoken in verified
        ],
    }


#: A library as a French-speaking person keeps one: their own French voice, another
#: French one, a Québec one, the vendor's own English voices verified abroad — and a
#: British voice the vendor lists under the American locale with its British accent.
#: Two of them are women's voices (« voice-marine », « voice-alice »), as the vendor labels.
LIBRARY: list[dict[str, Any]] = [
    _voice(
        OWN,
        native="fr",
        accent="standard",
        verified=(("fr", "fr-FR", "standard"), ("en", "en-US", None), ("ja", "ja-JP", "tohoku")),
    ),
    _voice(
        "voice-marine",
        native="fr",
        accent="parisian",
        gender="female",
        verified=(("fr", "fr-FR", "parisian"),),
    ),
    _voice(
        "voice-adam-quebec",
        native="fr",
        accent="quebec",
        verified=(("fr", "fr-CA", "quebec"), ("es", "es-ES", "peninsular")),
    ),
    _voice(
        "voice-archer-british",
        native="en",
        accent="british",
        verified=(("en", "en-GB", "british"), ("en", "en-US", "en-british")),
    ),
    _voice(
        "voice-roger",
        native="en",
        accent="american",
        category="premade",
        verified=(
            ("en", "en-US", "american"),
            ("es", "es-ES", "standard"),
            ("de", "de-DE", "standard"),
            ("fr", "fr-FR", "standard"),
        ),
    ),
    _voice(
        "voice-alice",
        native="en",
        accent="british",
        category="premade",
        gender="female",
        verified=(
            ("en", "en-GB", "british"),
            ("it", "it-IT", "standard"),
            ("zh", "cmn-CN", "standard"),
        ),
    ),
    _voice(
        "voice-community",
        native="pt",
        verified=(("es", "es-ES", "es-mexican"), ("de", None, "other")),
    ),
]


def _agent(voice_id: str = OWN, presets: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "conversation_config": {
            "agent": {"language": "fr", "prompt": {"prompt": "PRIVATE", "llm": "fixture"}},
            "tts": {"voice_id": voice_id, "model_id": "eleven_v4_turbo", "speed": 1.15},
            "language_presets": presets or {},
        }
    }


@pytest.mark.parametrize(
    ("variant", "voice"),
    [
        # A native voice of the library, of the practised region first.
        ("en-GB", "voice-alice"),
        # A British voice the vendor lists under the American locale (« en-british ») is not
        # American: measured on a real library, it came first by name.
        ("en-US", "voice-roger"),
        # No native voice: one of the vendor's own, verified for the language.
        ("es-ES", "voice-roger"),
        ("de-DE", "voice-roger"),
        ("it-IT", "voice-alice"),
        ("zh-CN", "voice-alice"),
        # The vendor's own before a community voice, even one of the practised region.
        ("es-MX", "voice-roger"),
    ],
)
def test_a_voice_of_another_language_gives_way_to_one_the_vendor_declares(
    variant: str, voice: str
) -> None:
    assert voice_for_variant(_agent(), LIBRARY, variant, None) == LanguageVoice(
        voice=voice, native=True
    )


@pytest.mark.parametrize(
    ("variant", "gender", "voice"),
    [
        # A woman of the quarter: the native woman's voice, before any man's of the region.
        ("en-GB", "female", "voice-alice"),
        ("en-US", "female", "voice-alice"),
        ("en-GB", "male", "voice-archer-british"),
        ("en-US", "male", "voice-roger"),
        # The vendor's own voice verified for the language, of the character's gender.
        ("it-IT", "female", "voice-alice"),
        ("de-DE", "male", "voice-roger"),
        # No voice of that gender is declared for the language: the language alone decides.
        ("es-ES", "female", "voice-roger"),
        ("it-IT", "male", "voice-alice"),
    ],
)
def test_a_character_is_heard_in_a_voice_of_its_own_gender(
    variant: str, gender: VoiceGender, voice: str
) -> None:
    """Heard on 2026-11-25 on the other agent-bound vendor: a woman in a man's voice."""
    spoken = voice_for_variant(_agent(), LIBRARY, variant, gender)

    assert spoken == LanguageVoice(voice=voice, native=True)


def test_the_persons_native_voice_of_the_other_gender_gives_way_to_one_of_the_characters() -> None:
    """A man's French voice does not play a woman where the library holds a woman's."""
    woman = voice_for_variant(_agent(), LIBRARY, "fr-FR", "female")
    without = [row for row in LIBRARY if row["voice_id"] != "voice-marine"]

    assert woman == LanguageVoice(voice="voice-marine", native=True)
    # The same voice plays a man; and a woman too when the library holds no woman's French voice.
    assert voice_for_variant(_agent(), LIBRARY, "fr-FR", "male") == LanguageVoice(None, True)
    assert voice_for_variant(_agent(), without, "fr-FR", "female") == LanguageVoice(None, True)


def test_the_gender_goes_before_the_region() -> None:
    """Québec French, a woman: the woman's voice of France, not the man's voice of Québec."""
    spoken = voice_for_variant(_agent(), LIBRARY, "fr-CA", "female")

    assert spoken == LanguageVoice(voice="voice-marine", native=True)
    # A man: the Québec voice, as when nobody declared a gender.
    assert voice_for_variant(_agent(), LIBRARY, "fr-CA", "male") == LanguageVoice(
        voice="voice-adam-quebec", native=True
    )


@pytest.mark.parametrize("label", ["neutral", None, ""])
def test_a_voice_whose_gender_the_vendor_does_not_say_is_not_presumed_wrong(
    label: str | None,
) -> None:
    unsaid = _voice("voice-unsaid", native="fr", accent="standard")
    unsaid["labels"]["gender"] = label

    for gender in ("female", "male"):
        spoken = voice_for_variant(_agent("voice-unsaid"), [unsaid, *LIBRARY], "fr-FR", gender)
        assert spoken == LanguageVoice(voice=None, native=True), (label, gender)


def test_a_preset_voice_of_the_other_gender_gives_way_to_one_of_the_characters() -> None:
    """The voice set on the portal for a language is the person's own: it stays, unless the
    vendor declares it of the other gender and the library holds one of the character's."""
    presets = {"en": {"overrides": {"tts": {"voice_id": "voice-roger"}}}}

    man = voice_for_variant(_agent(presets=presets), LIBRARY, "en-GB", "male")
    woman = voice_for_variant(_agent(presets=presets), LIBRARY, "en-GB", "female")

    assert man == LanguageVoice(voice="voice-roger", native=True)
    assert woman == LanguageVoice(voice="voice-alice", native=True)


def test_the_persons_voice_stays_when_it_is_native_and_of_the_practised_region() -> None:
    """A voice of France practising the French of France: their own, whatever else is there."""
    assert voice_for_variant(_agent(), LIBRARY, "fr-FR", None) == LanguageVoice(
        voice=None, native=True
    )


def test_a_native_voice_of_another_region_gives_way_to_one_of_the_practised_region() -> None:
    """The variant is what is practised: a voice of France gives way to one of Québec, and
    stays when the library holds none."""
    spoken = voice_for_variant(_agent(), LIBRARY, "fr-CA", None)
    without = [row for row in LIBRARY if row["voice_id"] != "voice-adam-quebec"]

    assert spoken == LanguageVoice(voice="voice-adam-quebec", native=True)
    assert voice_for_variant(_agent(), without, "fr-CA", None) == LanguageVoice(
        voice=None, native=True
    )


def test_a_native_voice_whose_region_the_vendor_does_not_say_stays() -> None:
    """A clone is verified nowhere: nothing says it is of another region, it is the person's."""
    clone = _voice("voice-clone", native="fr", accent="fr-standard")

    for variant in ("fr-FR", "fr-CA"):
        spoken = voice_for_variant(_agent("voice-clone"), [clone, *LIBRARY], variant, None)
        assert spoken == LanguageVoice(voice=None, native=True), variant


def test_a_native_voice_of_the_practised_region_comes_first() -> None:
    """An English-speaking person practising Québec French: the Québec voice, not the first."""
    spoken = voice_for_variant(_agent("voice-roger"), LIBRARY, "fr-CA", None)

    assert spoken == LanguageVoice(voice="voice-adam-quebec", native=True)


def test_the_voice_the_person_set_for_the_language_on_the_portal_wins() -> None:
    """A language preset carrying a voice is the person's own choice for that language."""
    presets = {
        "es": {"overrides": {"tts": {"voice_id": "voice-community"}}},
        "en": {"overrides": {"tts": None, "agent": {"first_message": "Hello"}}},
    }

    chosen = voice_for_variant(_agent(presets=presets), LIBRARY, "es-ES", None)
    without = voice_for_variant(_agent(presets=presets), LIBRARY, "en-GB", None)

    assert chosen == LanguageVoice(voice="voice-community", native=True)
    # A preset that names no voice decides nothing.
    assert without == LanguageVoice(voice="voice-alice", native=True)


def test_a_library_that_declares_no_voice_for_the_language_names_none() -> None:
    library = [row for row in LIBRARY if row["voice_id"] in (OWN, "voice-marine")]

    assert voice_for_variant(_agent(), library, "de-DE", None) == LanguageVoice(
        voice=None, native=False
    )
    assert voice_for_variant(_agent(), [], "de-DE", None) == LanguageVoice(voice=None, native=False)


def test_the_choice_does_not_depend_on_the_listings_order() -> None:
    reversed_library = list(reversed(LIBRARY))

    for variant in ("en-GB", "es-ES", "it-IT", "fr-CA"):
        assert voice_for_variant(_agent(), LIBRARY, variant, None) == voice_for_variant(
            _agent(), reversed_library, variant, None
        )


def _provider(
    agents: dict[str, dict[str, Any]], library: list[dict[str, Any]] | Exception
) -> ElevenLabsLiveProvider:
    def answer(request: httpx.Request) -> httpx.Response:
        agent_id = request.url.path.rsplit("/", 1)[-1]
        if agent_id not in agents:
            return httpx.Response(404, json={"detail": {"status": "not_found"}})
        return httpx.Response(200, json=agents[agent_id])

    async def voices(api_key: str) -> list[dict[str, Any]]:
        if isinstance(library, Exception):
            raise library
        return library

    provider = ElevenLabsLiveProvider()
    provider._client = lambda api_key: ElevenLabsAgentsClient(  # type: ignore[method-assign]
        api_key, transport=httpx.MockTransport(answer)
    )
    provider._library_voices = voices  # type: ignore[method-assign]
    return provider


def _inputs(model: str = "agent_person") -> LiveSetupInputs:
    return LiveSetupInputs(
        model=model,
        voice=LIVE_PORTAL_VOICE,
        thinking_level=None,
        system_instruction="Play a ticket clerk.",
        tool_declaration=None,
        preferences=LivePreferences(),
        trigger_tokens=25_000,
        target_tokens=8_000,
        resumable=False,
    )


def test_the_provider_declares_that_its_voices_carry_a_language() -> None:
    provider = ElevenLabsLiveProvider()
    assert provider.voice_language == "bound"
    assert isinstance(provider, LanguageVoices)


async def test_the_provider_reads_the_persons_agent_and_library() -> None:
    provider = _provider({"agent_person": _agent()}, LIBRARY)

    spoken = await provider.language_voice("key", _inputs(), "es-ES", None)

    assert spoken == LanguageVoice(voice="voice-roger", native=True)


@pytest.mark.parametrize(
    "failure",
    [
        httpx.ConnectError("library unreachable"),
        httpx.HTTPStatusError(
            "refused",
            request=httpx.Request("GET", "https://vendor.invalid/v1/voices"),
            response=httpx.Response(401),
        ),
        ValueError("not JSON"),
    ],
)
async def test_a_library_that_cannot_be_read_names_nothing_and_refuses_nothing(
    failure: Exception,
) -> None:
    """A voice lookup never refuses a session: the start decides on its own reads."""
    provider = _provider({"agent_person": _agent()}, failure)

    spoken = await provider.language_voice("key", _inputs(), "es-ES", None)

    assert spoken == LanguageVoice(voice=None, native=False)


async def test_an_agent_that_cannot_be_read_names_nothing() -> None:
    provider = _provider({}, LIBRARY)

    spoken = await provider.language_voice("key", _inputs("agent_gone"), "es-ES", None)

    assert spoken == LanguageVoice(voice=None, native=False)


def _sound(body: dict[str, Any]) -> tuple[object, object, object]:
    tts = body["conversation_config"]["tts"]
    return tts.get("voice_id"), tts.get("speed"), body["conversation_config"]["agent"]["language"]


def test_the_empty_agent_speaks_in_the_voice_the_rehearsal_names_at_a_neutral_pace() -> None:
    source = _agent()
    before = deepcopy(source)

    named = elevenlabs_isolated.isolated_agent_config(
        source, "Fixture", language="es", voice="voice-roger"
    )
    kept = elevenlabs_isolated.isolated_agent_config(source, "Fixture", language="fr")

    assert _sound(named) == ("voice-roger", VOICE_AGENT_NEUTRAL_SPEED, "es")
    # No voice named: the person's own, at the pace they tuned for it.
    assert _sound(kept) == (OWN, 1.15, "fr")
    assert source == before
    assert elevenlabs_isolated.is_isolated(named)


def _workspace(agents: dict[str, dict[str, Any]]) -> ElevenLabsAgentsClient:
    """A workspace holding ``agents``: reads, creations and patches (merged) on that state."""

    def merge(target: dict[str, Any], patch: dict[str, Any]) -> None:
        for key, value in patch.items():
            if isinstance(value, dict) and isinstance(target.get(key), dict):
                merge(target[key], value)
            else:
                target[key] = deepcopy(value)

    def answer(request: httpx.Request) -> httpx.Response:
        import json

        agent_id = request.url.path.rsplit("/", 1)[-1]
        if request.url.path.endswith("/agents/create"):
            agent_id = f"agent_private_{len(agents)}"
            agents[agent_id] = json.loads(request.content)
            return httpx.Response(200, json={"agent_id": agent_id})
        if agent_id not in agents:
            return httpx.Response(404, json={"detail": {"status": "not_found"}})
        if request.method == "PATCH":
            merge(agents[agent_id], json.loads(request.content))
        return httpx.Response(200, json=agents[agent_id])

    return ElevenLabsAgentsClient("inert-key", transport=httpx.MockTransport(answer))


async def test_the_voice_is_written_read_back_then_the_persons_own_returns() -> None:
    """One empty agent serves every rehearsal: a language session, then a Theatre one."""
    agents: dict[str, dict[str, Any]] = {"agent_person": _agent()}
    client = _workspace(agents)

    agent_id = await elevenlabs_isolated.create_isolated_agent(
        client, "agent_person", "LIA rehearsal m", language="es", voice="voice-roger"
    )
    assert _sound(agents[agent_id]) == ("voice-roger", VOICE_AGENT_NEUTRAL_SPEED, "es")
    proven = await elevenlabs_isolated.checked_isolated_agent(
        client, agent_id, target="es", voice="voice-roger"
    )
    assert proven is not None

    await elevenlabs_isolated.refresh_isolated_agent(client, "agent_person", agent_id)
    assert _sound(agents[agent_id]) == (OWN, 1.15, "fr")
    assert await elevenlabs_isolated.checked_isolated_agent(client, agent_id) is not None
    # The voice of the language session is no longer the one it speaks with.
    stale = await elevenlabs_isolated.checked_isolated_agent(
        client, agent_id, target="fr", voice="voice-roger"
    )
    assert stale is None


async def test_a_refused_agent_read_is_still_the_vendors_refusal_at_the_start() -> None:
    """The lookup swallows nothing the start depends on: the creation raises it."""
    with pytest.raises(ElevenLabsAgentsError):
        await elevenlabs_isolated.create_isolated_agent(
            _workspace({}), "agent_gone", "LIA rehearsal m", language="es", voice="voice-roger"
        )
