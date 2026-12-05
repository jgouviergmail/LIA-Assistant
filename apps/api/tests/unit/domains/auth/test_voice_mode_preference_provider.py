"""The voice preference says who receives the audio in « remote » mode (ADR-345).

The privacy notice used to name ElevenLabs whatever the administrator chose;
the endpoint now publishes the ``voice_transcription`` slot's provider, and
« available » follows that provider's switch and key.
"""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace

import pytest

from src.domains.auth.router import get_voice_mode_preference
from src.domains.llm_config.cache import LLMConfigOverrideCache

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _clean_cache() -> Iterator[None]:
    LLMConfigOverrideCache.reset()
    yield
    LLMConfigOverrideCache.reset()


@pytest.mark.parametrize(
    ("keys", "available"),
    [({"fishaudio": "sk-fish"}, True), ({"elevenlabs": "sk-eleven"}, False)],
)
async def test_it_names_the_slots_engine_and_its_own_readiness(
    keys: dict[str, str], available: bool
) -> None:
    LLMConfigOverrideCache._overrides = {
        "voice_transcription": {"provider": "fishaudio", "model": "transcribe-1"}
    }
    LLMConfigOverrideCache._provider_keys = keys
    LLMConfigOverrideCache._loaded = True
    user = SimpleNamespace(voice_mode_enabled=True, voice_stt_mode="remote")

    answer = await get_voice_mode_preference(user=user)  # type: ignore[arg-type]

    assert answer.stt_remote_provider == "fishaudio"
    assert answer.stt_remote_available is available
    # A vendor's engine: the screen may say « billed » and « cloud ».
    assert answer.stt_remote_billed is True


async def test_an_engine_the_instance_runs_is_ready_by_its_address_and_bills_nothing() -> None:
    """Ollama (ADR-267 amendment 2026-12-04): its « key » is the server's address."""
    LLMConfigOverrideCache._overrides = {
        "voice_transcription": {"provider": "ollama", "model": "voxtral"}
    }
    LLMConfigOverrideCache._provider_keys = {"ollama": "http://ollama.test:11434"}
    LLMConfigOverrideCache._loaded = True
    user = SimpleNamespace(voice_mode_enabled=True, voice_stt_mode="remote")

    answer = await get_voice_mode_preference(user=user)  # type: ignore[arg-type]

    assert (answer.stt_remote_provider, answer.stt_remote_available) == ("ollama", True)
    # The settings must not say « billed », nor « cloud », of the instance's own server.
    assert answer.stt_remote_billed is False
