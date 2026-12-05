"""A speech slot names a model its provider serves, of its kind, at a price its recorder reads.

Measured 2026-10-13: Fish Audio serves AND bills an unknown ``model`` header as
``s2.1-pro``. Nothing held a slot's provider and model together, so
``provider=fishaudio, model=eleven_v4`` would have spoken through Fish while LIA
priced the line at ElevenLabs' tariff. The admin form offers a provider's own
models; this is the write path's half of the promise.

A provider whose catalogue is its own server's (Ollama) is known per WORKER:
the write path asks the server before it judges (ADR-267 amendment 2026-12-04).
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import HTTPException

from src.domains.llm_config import speech_validation
from src.domains.llm_config.constants import LLM_DEFAULTS
from src.domains.llm_config.speech_validation import (
    refuse_unserved_speech_model,
    refuse_unserved_speech_write,
)
from src.infrastructure.cache.pricing_cache import CachedModelPrice
from src.infrastructure.llm.model_profiles import PROFILE_AUDIO_INPUT, ModelProfile

pytestmark = pytest.mark.unit

#: model → (provider, kind, pricing unit or None for unpriced)
_CATALOGUE: dict[str, tuple[str, str, str | None]] = {
    "s2.1-pro-free": ("fishaudio", "tts", "per_1m_tokens"),
    "eleven_v4": ("elevenlabs", "tts", "per_1m_tokens"),
    "edge-tts": ("edge", "tts", None),
    "scribe_v2": ("elevenlabs", "audio", "per_audio_hour"),
    "gpt-4.1": ("openai", "chat", "per_1m_tokens"),
    "unpriced-tts": ("fishaudio", "tts", None),
    "minute-tts": ("fishaudio", "tts", "per_audio_minute"),
    # The instance's own Ollama server: discovered, never priced.
    "phonon": ("ollama", "tts", None),
    "voxtral": ("ollama", "chat", None),
    "qwen-local": ("ollama", "chat", None),
}

#: The chat models whose own server says they take audio in.
_TAKES_AUDIO = frozenset({"voxtral"})


@pytest.fixture(autouse=True)
def catalogue(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    cache = speech_validation.ModelCapabilitiesCache

    def get(model: str) -> ModelProfile | None:
        entry = _CATALOGUE.get(model)
        if entry is None:
            return None
        return ModelProfile(
            model_id=model, kind=entry[1], metadata={PROFILE_AUDIO_INPUT: model in _TAKES_AUDIO}
        )

    def provider_of(model: str) -> str | None:
        entry = _CATALOGUE.get(model)
        return None if entry is None else entry[0]

    def price_of(model: str) -> CachedModelPrice | None:
        entry = _CATALOGUE.get(model)
        if entry is None or entry[2] is None:
            return None
        return CachedModelPrice(
            input_unit_price=1.0,
            output_unit_price=0.0,
            cached_input_unit_price=1.0,
            pricing_unit=entry[2],
        )

    monkeypatch.setattr(cache, "is_loaded", classmethod(lambda cls: True))
    monkeypatch.setattr(cache, "get", classmethod(lambda cls, model: get(model)))
    monkeypatch.setattr(cache, "get_provider", classmethod(lambda cls, model: provider_of(model)))
    monkeypatch.setattr(speech_validation, "is_cache_initialized", lambda: True)
    monkeypatch.setattr(speech_validation, "get_cached_model_price", price_of)
    yield


def refusal(llm_type: str, provider: str | None, model: str | None) -> dict[str, Any]:
    with pytest.raises(HTTPException) as caught:
        refuse_unserved_speech_model(llm_type, provider, model)
    assert caught.value.status_code == 422
    detail = caught.value.detail
    assert isinstance(detail, dict)
    return detail


class TestAcceptedConfigurations:
    @pytest.mark.parametrize(
        ("llm_type", "provider", "model"),
        [
            ("voice_tts", "fishaudio", "s2.1-pro-free"),
            ("radio_voice", "elevenlabs", "eleven_v4"),
            ("voice_tts", "edge", "edge-tts"),  # the free engine needs no tariff
            ("voice_transcription", "elevenlabs", "scribe_v2"),
            # The instance's own server: a speech model speaks, and a chat model
            # that takes audio in transcribes (ADR-267 amendment 2026-12-04).
            ("voice_tts", "ollama", "phonon"),
            ("radio_voice", "ollama", "phonon"),
            ("voice_transcription", "ollama", "voxtral"),
        ],
    )
    def test_a_coherent_choice_passes(self, llm_type: str, provider: str, model: str) -> None:
        refuse_unserved_speech_model(llm_type, provider, model)

    @pytest.mark.parametrize("provider", [None, LLM_DEFAULTS["voice_tts"].provider])
    def test_a_model_left_to_the_default_keeps_its_default_provider(
        self, provider: str | None
    ) -> None:
        refuse_unserved_speech_model("voice_tts", provider, None)

    def test_a_chat_slot_is_not_this_rules(self) -> None:
        refuse_unserved_speech_model("response", "fishaudio", "s2.1-pro-free")

    def test_without_evidence_nothing_is_refused(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            speech_validation.ModelCapabilitiesCache, "is_loaded", classmethod(lambda cls: False)
        )
        refuse_unserved_speech_model("voice_tts", "fishaudio", "nothing-known")

    def test_an_omitted_provider_is_the_slots_default(self) -> None:
        """With no provider the slot's default provider stands: its own model passes."""
        refuse_unserved_speech_model("voice_tts", None, LLM_DEFAULTS["voice_tts"].model)


class TestRefusals:
    @pytest.mark.parametrize("loaded", [False, True])
    def test_switching_provider_cannot_inherit_the_other_providers_default_model(
        self,
        monkeypatch: pytest.MonkeyPatch,
        loaded: bool,
    ) -> None:
        default = LLM_DEFAULTS["voice_tts"]
        provider = "fishaudio" if default.provider != "fishaudio" else "edge"
        monkeypatch.setattr(
            speech_validation.ModelCapabilitiesCache, "is_loaded", classmethod(lambda cls: loaded)
        )
        detail = refusal("voice_tts", provider, None)
        assert detail["type"] == "model_provider_mismatch"
        assert detail["ctx"] == {"model": default.model, "provider": default.provider}

    def test_an_unknown_model(self) -> None:
        detail = refusal("voice_tts", "fishaudio", "s9-ultra")
        assert detail["type"] == "unknown_model"
        assert detail["ctx"] == {"model": "s9-ultra"}

    def test_a_model_of_another_provider(self) -> None:
        detail = refusal("voice_tts", "fishaudio", "eleven_v4")
        assert detail["type"] == "model_provider_mismatch"
        assert detail["ctx"] == {"model": "eleven_v4", "provider": "elevenlabs"}

    def test_a_model_of_another_kind(self) -> None:
        detail = refusal("voice_tts", "openai", "gpt-4.1")
        assert detail["type"] == "model_kind_mismatch"
        assert detail["ctx"] == {"model": "gpt-4.1", "kind": "chat", "required_kind": "tts"}

    def test_a_chat_model_that_takes_no_audio_cannot_transcribe(self) -> None:
        detail = refusal("voice_transcription", "ollama", "qwen-local")
        assert detail["type"] == "model_kind_mismatch"
        # Taking audio in fills a transcription slot, never a synthesis one.
        assert refusal("voice_tts", "ollama", "voxtral")["type"] == "model_kind_mismatch"

    def test_a_transcription_model_for_synthesis(self) -> None:
        assert refusal("radio_voice", "elevenlabs", "scribe_v2")["type"] == "model_kind_mismatch"

    def test_a_tariff_its_recorder_cannot_read(self) -> None:
        """A synthesis is priced per million billed units; a per-minute row prices it at zero."""
        detail = refusal("voice_tts", "fishaudio", "minute-tts")
        assert detail["type"] == "model_pricing_unit_mismatch"
        assert detail["ctx"] == {"model": "minute-tts", "pricing_unit": "per_audio_minute"}

    def test_a_transcription_tariff_per_million_units_is_unreadable_too(self) -> None:
        _CATALOGUE["token-stt"] = ("elevenlabs", "audio", "per_1m_tokens")
        try:
            detail = refusal("voice_transcription", "elevenlabs", "token-stt")
        finally:
            del _CATALOGUE["token-stt"]
        assert detail["type"] == "model_pricing_unit_mismatch"

    def test_a_model_with_no_tariff_is_not_this_rules_to_refuse(self) -> None:
        """Free engine or unpriced one: only the voice families can tell (absence of evidence)."""
        refuse_unserved_speech_model("voice_tts", "fishaudio", "unpriced-tts")

    def test_a_cold_pricing_cache_refuses_nothing_on_price(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(speech_validation, "is_cache_initialized", lambda: False)
        refuse_unserved_speech_model("voice_tts", "fishaudio", "minute-tts")


class TestAServerHeldCatalogue:
    """What a worker knows of the Ollama server is its own memory.

    Production runs several workers: the administrator's listing reached one of
    them, the save reaches another — which answered « not in the catalogue » for
    a model the server holds.
    """

    @staticmethod
    def _server(monkeypatch: pytest.MonkeyPatch, *, lists: dict[str, str] | None) -> list[str]:
        """An Ollama server asked at write time; ``lists=None`` answers nothing."""
        asked: list[str] = []

        async def discovery() -> list[object]:
            asked.append("asked")
            if lists is None:
                return []
            for model, kind in lists.items():
                monkeypatch.setitem(_CATALOGUE, model, ("ollama", kind, None))
            return [object()] * max(1, len(lists))

        monkeypatch.setattr(speech_validation, "refresh_ollama_capabilities", discovery)
        return asked

    @staticmethod
    async def _refusal(llm_type: str, provider: str, model: str | None) -> dict[str, Any]:
        with pytest.raises(HTTPException) as caught:
            await refuse_unserved_speech_write(llm_type, provider, model)
        assert caught.value.status_code == 422
        detail = caught.value.detail
        assert isinstance(detail, dict)
        return detail

    async def test_a_worker_that_never_asked_learns_the_model_before_judging_it(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        asked = self._server(monkeypatch, lists={"pulled-yesterday": "tts"})
        assert "pulled-yesterday" not in _CATALOGUE  # this worker never heard of it

        await refuse_unserved_speech_write("voice_tts", "ollama", "pulled-yesterday")

        assert asked == ["asked"]

    async def test_a_server_that_holds_no_such_model_refuses_it(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self._server(monkeypatch, lists={"another-model": "tts"})
        detail = await self._refusal("voice_tts", "ollama", "never-pulled")
        assert detail["type"] == "unknown_model"

    async def test_a_server_that_answers_nothing_proves_nothing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self._server(monkeypatch, lists=None)

        # Nothing is refused on what an unreachable server would have said…
        await refuse_unserved_speech_write("voice_tts", "ollama", "never-heard-of")
        # …and what needs no catalogue still is: the default model is another provider's.
        detail = await self._refusal("voice_tts", "ollama", None)
        assert detail["type"] == "model_provider_mismatch"

    @pytest.mark.parametrize(
        ("llm_type", "provider", "model"),
        [("voice_tts", "fishaudio", "s2.1-pro-free"), ("response", "ollama", "qwen-local")],
    )
    async def test_no_server_is_asked_for_another_provider_or_another_kind_of_slot(
        self, monkeypatch: pytest.MonkeyPatch, llm_type: str, provider: str, model: str
    ) -> None:
        asked = self._server(monkeypatch, lists={})

        await refuse_unserved_speech_write(llm_type, provider, model)

        assert asked == []
