"""A Fish Audio rehearsal speaks a practised language in a voice the vendor declares for it.

Heard on 2026-11-25: a French voice on an agent published in Spanish spoke
Spanish with a French accent — whatever the language tag (the vendor: « It is
not passed to the speech model and does not change the voice, accent »). The
real clients run on ``httpx.MockTransport`` against the stateful fake of the
vendor (``tests/helpers/fishaudio_agents_vendor``), whose library applies the
filters the real listing applied that day.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest

from src.core.constants import (
    FISHAUDIO_OFFICIAL_AUTHOR_ID,
    LIVE_PORTAL_VOICE,
    VOICE_AGENT_NEUTRAL_SPEED,
)
from src.core.training import VoiceGender
from src.domains.live.preferences import LivePreferences
from src.domains.live.providers import LiveSetupInputs
from src.domains.live.providers.fishaudio_live import FishAudioLiveProvider
from src.domains.live.providers.protocol import LanguageVoice, LanguageVoices
from src.domains.voice.expressive_cues import NO_CUES
from src.domains.voice.fishaudio import voices as library_module
from src.infrastructure.llm.providers.fishaudio_agents import FishAudioAgentsClient
from tests.helpers.fishaudio_agents_vendor import FishAudioVendor, default_config

pytestmark = pytest.mark.unit

PERSON = "p" * 32
KEY = "sk-fish-test"
#: The person's own voice: a library voice the vendor declares French.
FRENCH_VOICE = "f" * 32
COMMUNITY = "c" * 32


def _hex(seed: str) -> str:
    return (seed * 32)[:32]


@pytest.fixture(autouse=True)
def free_slots(monkeypatch: pytest.MonkeyPatch) -> None:
    """The account's allowance is Redis's: every request finds a free slot here."""

    @asynccontextmanager
    async def free(provider: str, api_key: str, *, timeout_seconds: float) -> AsyncIterator[None]:
        yield

    monkeypatch.setattr(library_module, "provider_slot", free)


def _person_config(voice_id: str = FRENCH_VOICE, speed: float = 1.2) -> dict[str, Any]:
    config = default_config()
    config["voice"] = {
        "voice_id": voice_id,
        "speaking_language": "fr",
        "tts_model": "s2.1-pro",
        "engine": "live3",
        "speed": speed,
    }
    return config


@pytest.fixture
def vendor() -> FishAudioVendor:
    workspace = FishAudioVendor(api_key=KEY)
    workspace.add_agent(PERSON, name="My agent", config=_person_config())
    workspace.add_voice(FRENCH_VOICE, languages=("fr",), author_id=COMMUNITY, task_count=65_000)
    # The vendor's own voices: one language each, tagged with their region and gender.
    for voice_id, language, tag, gender, uses in (
        (_hex("1"), "es", "es-es", "female", 25_000),
        (_hex("2"), "es", "es-mx", "male", 16_000),
        (_hex("3"), "es", "es-mx", "male", 260),
        (_hex("4"), "de", "de-at", "male", 2_300),
        (_hex("5"), "en", "en-gb", "female", 1_400),
        (_hex("7"), "es", "es-mx", "female", 90),
        (_hex("8"), "en", "en-us", "male", 700),
    ):
        workspace.add_voice(
            voice_id,
            languages=(language,),
            tags=("conversational", gender, tag),
            author_id=FISHAUDIO_OFFICIAL_AUTHOR_ID,
            task_count=uses,
        )
    # A community voice of the language, far more used: never the vendor's own.
    workspace.add_voice(
        _hex("9"), languages=("es",), tags=("es-mx",), author_id=COMMUNITY, task_count=9_999_999
    )
    return workspace


def _provider(vendor: FishAudioVendor) -> FishAudioLiveProvider:
    provider = FishAudioLiveProvider()
    transport = httpx.MockTransport(vendor)
    provider._client = lambda api_key: FishAudioAgentsClient(  # type: ignore[method-assign]
        api_key, transport=transport
    )
    provider._voice_library_transport = lambda: transport  # type: ignore[method-assign]
    return provider


def _inputs(model: str = PERSON) -> LiveSetupInputs:
    return LiveSetupInputs(
        model=model,
        voice=LIVE_PORTAL_VOICE,
        thinking_level=None,
        system_instruction="Play a ticket clerk.",
        tool_declaration=None,
        preferences=LivePreferences(),
        trigger_tokens=25_000,
        target_tokens=8_000,
        audio_transport="webrtc",
        resumable=False,
    )


def test_the_provider_declares_that_its_voices_carry_a_language() -> None:
    provider = FishAudioLiveProvider()
    assert provider.voice_language == "bound"
    assert isinstance(provider, LanguageVoices)


@pytest.mark.parametrize(
    ("variant", "voice"),
    [
        # The vendor's own most used voice of the variant.
        ("es-MX", _hex("2")),
        ("es-ES", _hex("1")),
        ("en-GB", _hex("5")),
        # No voice of the variant's region: the vendor's own most used of the language.
        ("de-DE", _hex("4")),
    ],
)
async def test_a_voice_of_another_language_gives_way_to_the_vendors_own(
    vendor: FishAudioVendor, variant: str, voice: str
) -> None:
    spoken = await _provider(vendor).language_voice(KEY, _inputs(), variant, None)

    assert spoken == LanguageVoice(voice=voice, native=True)
    # Nothing was written at the vendor to find it.
    assert {method for method, _path, _body in vendor.calls} == {"GET"}


@pytest.mark.parametrize(
    ("variant", "gender", "voice"),
    [
        # The vendor's own voice of the variant AND of the character's gender, however
        # little used beside the other gender's.
        ("es-MX", "female", _hex("7")),
        ("es-MX", "male", _hex("2")),
        ("es-ES", "female", _hex("1")),
        # No voice of that gender in the practised region: one of the language, of that gender.
        ("es-ES", "male", _hex("2")),
        ("en-GB", "male", _hex("8")),
        # No voice of that gender in the language at all: the language alone decides.
        ("de-DE", "female", _hex("4")),
    ],
)
async def test_a_character_is_heard_in_a_voice_of_its_own_gender(
    vendor: FishAudioVendor, variant: str, gender: VoiceGender, voice: str
) -> None:
    """Heard on 2026-11-25: a bookseller, a woman, spoke German in a man's voice."""
    spoken = await _provider(vendor).language_voice(KEY, _inputs(), variant, gender)

    assert spoken == LanguageVoice(voice=voice, native=True)
    assert {method for method, _path, _body in vendor.calls} == {"GET"}


async def test_the_persons_voice_of_the_other_gender_gives_way_in_its_own_language(
    vendor: FishAudioVendor,
) -> None:
    """A man's voice does not play a woman, even in the language it was made in."""
    vendor.voices[FRENCH_VOICE]["tags"] = ["male", "narration"]
    vendor.add_voice(
        _hex("6"),
        languages=("fr",),
        tags=("female", "fr-fr"),
        author_id=FISHAUDIO_OFFICIAL_AUTHOR_ID,
        task_count=40,
    )
    provider = _provider(vendor)

    assert await provider.language_voice(KEY, _inputs(), "fr-FR", "female") == LanguageVoice(
        voice=_hex("6"), native=True
    )
    # The same voice plays a man, and a character nobody declared the gender of.
    for gender in ("male", None):
        kept = await provider.language_voice(KEY, _inputs(), "fr-FR", gender)
        assert kept == LanguageVoice(voice=None, native=True)


async def test_a_voice_whose_gender_the_vendor_does_not_say_is_not_presumed_wrong(
    vendor: FishAudioVendor,
) -> None:
    """The person's French voice carries no gender tag: it plays either character."""
    for gender in ("female", "male"):
        kept = await _provider(vendor).language_voice(KEY, _inputs(), "fr-FR", gender)
        assert kept == LanguageVoice(voice=None, native=True)


async def test_a_voice_of_the_other_gender_stays_when_the_vendor_has_none_of_the_characters(
    vendor: FishAudioVendor,
) -> None:
    vendor.voices[FRENCH_VOICE]["tags"] = ["male"]

    kept = await _provider(vendor).language_voice(KEY, _inputs(), "fr-FR", "female")

    assert kept == LanguageVoice(voice=None, native=True)


async def test_the_persons_voice_stays_when_the_vendor_declares_it_for_the_language(
    vendor: FishAudioVendor,
) -> None:
    spoken = await _provider(vendor).language_voice(KEY, _inputs(), "fr-CA", None)

    assert spoken == LanguageVoice(voice=None, native=True)
    # The vendor's own shelf is not even read.
    assert not any(path == "/model" for _method, path, _body in vendor.calls)


async def test_a_voice_declared_for_several_languages_stays_for_each(
    vendor: FishAudioVendor,
) -> None:
    vendor.voices[FRENCH_VOICE]["languages"] = ["fr", "es"]

    spoken = await _provider(vendor).language_voice(KEY, _inputs(), "es-ES", None)

    assert spoken == LanguageVoice(voice=None, native=True)


async def test_a_voice_tagged_with_another_region_gives_way_to_one_of_the_practised_region(
    vendor: FishAudioVendor,
) -> None:
    """The variant is what is practised: a voice the vendor tags « France » gives way to its own
    voice of Québec, and stays when the vendor has none."""
    vendor.voices[FRENCH_VOICE]["tags"] = ["male", "fr-fr"]
    provider = _provider(vendor)

    assert await provider.language_voice(KEY, _inputs(), "fr-FR", None) == LanguageVoice(None, True)
    # The vendor names no voice of Québec: the person's own French voice stays, and is native.
    assert await provider.language_voice(KEY, _inputs(), "fr-CA", None) == LanguageVoice(None, True)

    vendor.add_voice(
        _hex("6"),
        languages=("fr",),
        tags=("conversational", "fr-ca"),
        author_id=FISHAUDIO_OFFICIAL_AUTHOR_ID,
        task_count=2_400,
    )
    quebec = await provider.language_voice(KEY, _inputs(), "fr-CA", None)
    assert quebec == LanguageVoice(voice=_hex("6"), native=True)


@pytest.mark.parametrize(
    ("variant", "spoken"),
    [
        ("en-US", LanguageVoice(voice=None, native=True)),
        ("es-MX", LanguageVoice(voice=_hex("2"), native=True)),
    ],
)
async def test_a_voice_of_the_speech_model_is_an_english_one(
    vendor: FishAudioVendor, variant: str, spoken: LanguageVoice
) -> None:
    """« clara » is a name of the speech model, not a library id: the library is not asked."""
    vendor.add_agent("n" * 32, config=_person_config(voice_id="clara"))

    assert await _provider(vendor).language_voice(KEY, _inputs("n" * 32), variant, None) == spoken
    assert not any(path == "/model/clara" for _method, path, _body in vendor.calls)


@pytest.mark.parametrize("unusable", [{"state": "training"}, {"dmca_taken_down": True}])
async def test_a_voice_that_cannot_speak_is_passed_over(
    vendor: FishAudioVendor, unusable: dict[str, Any]
) -> None:
    vendor.voices[_hex("2")].update(unusable)

    spoken = await _provider(vendor).language_voice(KEY, _inputs(), "es-MX", None)

    assert spoken == LanguageVoice(voice=_hex("3"), native=True)


async def test_a_language_the_vendor_has_no_voice_of_keeps_the_persons_said_not_native(
    vendor: FishAudioVendor,
) -> None:
    spoken = await _provider(vendor).language_voice(KEY, _inputs(), "it-IT", None)

    assert spoken == LanguageVoice(voice=None, native=False)


async def test_a_voice_the_library_no_longer_holds_declares_nothing(
    vendor: FishAudioVendor,
) -> None:
    """The person's voice was removed from the library: it is declared for no language."""
    del vendor.voices[FRENCH_VOICE]

    spoken = await _provider(vendor).language_voice(KEY, _inputs(), "fr-FR", None)

    assert spoken == LanguageVoice(voice=None, native=False)


@pytest.mark.parametrize("suffix", ["/model", f"/model/{FRENCH_VOICE}", "/versions"])
async def test_a_vendor_that_cannot_be_read_names_nothing_and_refuses_nothing(
    vendor: FishAudioVendor, suffix: str
) -> None:
    """A voice lookup never refuses a session: the start decides on its own reads."""
    vendor.refusals[("GET", suffix)] = 500

    spoken = await _provider(vendor).language_voice(KEY, _inputs(), "es-MX", None)

    assert spoken == LanguageVoice(voice=None, native=False)


async def test_an_agent_never_published_names_nothing(vendor: FishAudioVendor) -> None:
    vendor.add_agent("u" * 32, published=False)

    spoken = await _provider(vendor).language_voice(KEY, _inputs("u" * 32), "es-MX", None)

    assert spoken == LanguageVoice(voice=None, native=False)


async def test_the_empty_agent_speaks_the_practised_language_in_its_voice_then_the_persons_again(
    vendor: FishAudioVendor,
) -> None:
    """The language, the voice and the pace are written at every start, and read back."""
    provider = _provider(vendor)
    spoken = await provider.language_voice(KEY, _inputs(), "es-MX", "female")
    assert spoken.voice == _hex("7")

    agent_id = await provider.create_isolated_agent(
        KEY, PERSON, "LIA rehearsal m", "", language="es", voice=spoken.voice
    )

    sound = vendor.live_config(agent_id)["voice"]
    assert (sound["voice_id"], sound["speaking_language"]) == (spoken.voice, "es")
    # The pace the person tuned for their own voice does not follow another one.
    assert sound["speed"] == VOICE_AGENT_NEUTRAL_SPEED
    proven = await provider.checked_isolated_agent(KEY, agent_id, target="es", voice=spoken.voice)
    assert proven is NO_CUES

    # A Theatre rehearsal after it: the person's own language, voice and pace.
    await provider.refresh_isolated_agent(KEY, PERSON, agent_id, "")
    sound = vendor.live_config(agent_id)["voice"]
    assert (sound["voice_id"], sound["speaking_language"], sound["speed"]) == (
        FRENCH_VOICE,
        "fr",
        1.2,
    )
    assert await provider.checked_isolated_agent(KEY, agent_id) is NO_CUES
    # The voice of the language session is no longer the one it speaks with.
    assert (
        await provider.checked_isolated_agent(KEY, agent_id, target="fr", voice=spoken.voice)
        is None
    )


async def test_a_kept_voice_keeps_the_pace_the_person_tuned_for_it(
    vendor: FishAudioVendor,
) -> None:
    provider = _provider(vendor)

    agent_id = await provider.create_isolated_agent(
        KEY, PERSON, "LIA rehearsal m", "", language="fr"
    )

    sound = vendor.live_config(agent_id)["voice"]
    assert (sound["voice_id"], sound["speed"]) == (FRENCH_VOICE, 1.2)
