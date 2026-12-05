"""Which remote engine transcribes, decided once (ADR-345).

Before: the voice mode's « remote » was ElevenLabs whatever the administrator
chose — available when an ElevenLabs key existed, billed under ElevenLabs —
while the meetings read the slot. Every reader now asks one resolution: the
``voice_transcription`` slot's provider, its kill switch, its key.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from src.core.config import settings
from src.core.remote_stt import (
    REMOTE_STT_FREE_PROVIDERS,
    REMOTE_STT_PROVIDERS,
    remote_stt_cost,
    remote_stt_credential,
    remote_stt_enabled,
    remote_stt_ready,
    remote_stt_slot,
)
from src.domains.llm_config.cache import LLMConfigOverrideCache

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _clean_cache() -> Iterator[None]:
    LLMConfigOverrideCache.reset()
    yield
    LLMConfigOverrideCache.reset()


def _slot(provider: str, model: str, keys: dict[str, str]) -> None:
    LLMConfigOverrideCache._overrides = {
        "voice_transcription": {"provider": provider, "model": model}
    }
    LLMConfigOverrideCache._provider_keys = dict(keys)
    LLMConfigOverrideCache._loaded = True


def test_the_slot_names_who_receives_the_audio() -> None:
    _slot("fishaudio", "transcribe-1-pro", {"fishaudio": "sk"})

    slot = remote_stt_slot()

    assert (slot.provider, slot.model) == ("fishaudio", "transcribe-1-pro")


def test_remote_is_ready_on_the_slots_key_not_on_another_providers() -> None:
    """An ElevenLabs key no longer makes a Fish Audio slot « available »."""
    _slot("fishaudio", "transcribe-1-pro", {"elevenlabs": "sk-eleven"})
    assert not remote_stt_ready()

    LLMConfigOverrideCache._provider_keys["fishaudio"] = "sk-fish"
    assert remote_stt_ready()


@pytest.mark.parametrize(
    ("provider", "switch"),
    [("fishaudio", "fishaudio_stt_enabled"), ("elevenlabs", "elevenlabs_stt_enabled")],
)
def test_a_providers_kill_switch_turns_its_remote_off(
    monkeypatch: pytest.MonkeyPatch, provider: str, switch: str
) -> None:
    _slot(provider, "model", {provider: "sk"})
    monkeypatch.setattr(settings, switch, False)

    assert not remote_stt_enabled(provider)
    assert not remote_stt_ready()


def test_openai_has_no_switch_and_an_unserved_provider_is_never_enabled() -> None:
    assert remote_stt_enabled("openai")
    assert not remote_stt_enabled("anthropic")


# --- The instance's own server (ADR-267 amendment 2026-12-04) -----------------


def test_an_ollama_slot_is_ready_on_its_servers_address(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    _slot("ollama", "voxtral", {"openai": "sk-other"})
    assert remote_stt_enabled("ollama")
    # Another provider's key is not its address.
    assert not remote_stt_ready()
    assert remote_stt_credential("ollama") is None

    LLMConfigOverrideCache._provider_keys["ollama"] = "http://ollama.test:11434"
    assert remote_stt_ready()

    # With no administrator's value, the environment names the server.
    del LLMConfigOverrideCache._provider_keys["ollama"]
    monkeypatch.setenv("OLLAMA_BASE_URL", " http://from-env:11434 ")
    assert remote_stt_credential("ollama") == "http://from-env:11434"
    assert remote_stt_ready()


def test_an_engine_the_instance_runs_costs_nothing_and_the_tariff_is_never_asked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def tariff(model: str, seconds: float) -> tuple[float, float]:
        raise AssertionError("the tariff was asked about a free engine")

    monkeypatch.setattr(
        "src.infrastructure.cache.pricing_cache.get_cached_cost_audio_usd_eur", tariff
    )
    assert REMOTE_STT_FREE_PROVIDERS <= set(REMOTE_STT_PROVIDERS)
    for provider in REMOTE_STT_FREE_PROVIDERS:
        assert remote_stt_cost(provider, "any-model", 3600.0) == (0.0, 0.0)


def test_a_billed_engine_costs_its_tariff_and_an_unknown_model_has_no_price(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    prices = {"scribe_v2": (0.22, 0.20)}
    monkeypatch.setattr(
        "src.infrastructure.cache.pricing_cache.get_cached_cost_audio_usd_eur",
        lambda model, seconds: prices.get(model, (0.0, 0.0)),
    )
    assert remote_stt_cost("elevenlabs", "scribe_v2", 3600.0) == (0.22, 0.20)
    # An absence of price, never a price of zero: only a free engine costs nothing.
    assert remote_stt_cost("elevenlabs", "never-priced", 3600.0) is None
