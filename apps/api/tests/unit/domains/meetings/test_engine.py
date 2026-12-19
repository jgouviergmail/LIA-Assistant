"""Engine resolution (ADR-258): slot provider first, then any provider with a key, then local."""

from __future__ import annotations

import pytest

from src.core.constants import (
    DEFAULT_ELEVENLABS_STT_MODEL,
    FISHAUDIO_STT_MODEL_DEFAULT,
    OPENAI_STT_MODEL_DEFAULT,
)
from src.domains.llm_config.cache import LLMConfigOverrideCache
from src.domains.meetings import engine as eng
from src.domains.meetings.models import MeetingSttEnginePreference, MeetingSttProvider

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _cache(monkeypatch: pytest.MonkeyPatch):
    LLMConfigOverrideCache.reset()
    LLMConfigOverrideCache._overrides = {}
    LLMConfigOverrideCache._loaded = True
    # No tariff knows the model: an unknown price, the honest answer.
    monkeypatch.setattr(eng, "remote_stt_cost", lambda provider, model, seconds: None)
    yield
    LLMConfigOverrideCache.reset()


def _keys(**keys: str) -> None:
    LLMConfigOverrideCache._provider_keys = dict(keys)


def test_auto_prefers_the_slot_provider_when_it_has_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    _keys(elevenlabs="sk_x", openai="sk-y")
    resolved = eng.resolve_engine(MeetingSttEnginePreference.AUTO)
    assert resolved is not None
    assert resolved.provider is MeetingSttProvider.ELEVENLABS
    assert resolved.model == DEFAULT_ELEVENLABS_STT_MODEL
    assert resolved.diarized is True
    assert resolved.api_key == "sk_x"
    assert resolved.cost_per_hour_eur is None  # no pricing row → unknown, never 0


def test_auto_falls_back_to_openai_when_elevenlabs_has_no_key() -> None:
    _keys(openai="sk-y")
    resolved = eng.resolve_engine(MeetingSttEnginePreference.AUTO)
    assert resolved is not None
    assert resolved.provider is MeetingSttProvider.OPENAI
    assert resolved.model == OPENAI_STT_MODEL_DEFAULT == "gpt-transcribe"
    # OpenAI's current model labels no speaker: the meeting says so before it records.
    assert resolved.diarized is False


def test_openai_announces_speakers_only_on_its_speaker_labelling_model() -> None:
    """The slot may still name the deprecated ``-diarize`` model: its transcript
    separates speakers, and the announcement says it, from the client's own predicate."""
    _keys(openai="sk-y")
    LLMConfigOverrideCache._overrides = {
        "voice_transcription": {"provider": "openai", "model": "gpt-4o-transcribe-diarize"}
    }
    resolved = eng.resolve_engine(MeetingSttEnginePreference.AUTO)
    assert resolved is not None
    assert (resolved.model, resolved.diarized) == ("gpt-4o-transcribe-diarize", True)


def test_auto_falls_back_to_local_when_no_provider_has_a_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _keys()
    monkeypatch.setattr(eng.settings, "voice_stt_enabled", True)
    monkeypatch.setattr(eng.settings, "meetings_local_rtf_estimate", 2.5)
    resolved = eng.resolve_engine(MeetingSttEnginePreference.AUTO)
    assert resolved is not None
    assert resolved.provider is MeetingSttProvider.LOCAL
    assert resolved.diarized is False
    assert resolved.local_rtf_estimate == 2.5
    assert resolved.api_key is None


def test_the_kill_switch_skips_elevenlabs(monkeypatch: pytest.MonkeyPatch) -> None:
    _keys(elevenlabs="sk_x", openai="sk-y")
    monkeypatch.setattr(eng.settings, "elevenlabs_stt_enabled", False)
    resolved = eng.resolve_engine(MeetingSttEnginePreference.AUTO)
    assert resolved is not None and resolved.provider is MeetingSttProvider.OPENAI


def test_remote_never_falls_back_to_local(monkeypatch: pytest.MonkeyPatch) -> None:
    _keys()
    monkeypatch.setattr(eng.settings, "voice_stt_enabled", True)
    assert eng.resolve_engine(MeetingSttEnginePreference.REMOTE) is None


def test_local_never_calls_a_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    _keys(elevenlabs="sk_x")
    monkeypatch.setattr(eng.settings, "voice_stt_enabled", True)
    resolved = eng.resolve_engine(MeetingSttEnginePreference.LOCAL)
    assert resolved is not None and resolved.provider is MeetingSttProvider.LOCAL
    monkeypatch.setattr(eng.settings, "voice_stt_enabled", False)
    assert eng.resolve_engine(MeetingSttEnginePreference.LOCAL) is None


def test_the_slot_model_is_honoured_for_its_provider() -> None:
    _keys(openai="sk-y")
    LLMConfigOverrideCache._overrides = {
        "voice_transcription": {"provider": "openai", "model": "gpt-4o-transcribe"}
    }
    resolved = eng.resolve_engine(MeetingSttEnginePreference.AUTO)
    assert resolved is not None
    assert (resolved.provider, resolved.model) == (MeetingSttProvider.OPENAI, "gpt-4o-transcribe")


def test_an_excluded_provider_is_skipped_and_the_chain_continues(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _keys(elevenlabs="key_id", openai="sk-y")
    monkeypatch.setattr(eng.settings, "voice_stt_enabled", True)
    monkeypatch.setattr(eng.settings, "meetings_local_rtf_estimate", 1.5)
    after_elevenlabs = eng.resolve_engine(
        MeetingSttEnginePreference.AUTO, exclude=frozenset({MeetingSttProvider.ELEVENLABS})
    )
    assert after_elevenlabs is not None and after_elevenlabs.provider is MeetingSttProvider.OPENAI
    after_both = eng.resolve_engine(
        MeetingSttEnginePreference.AUTO,
        exclude=frozenset({MeetingSttProvider.ELEVENLABS, MeetingSttProvider.OPENAI}),
    )
    assert after_both is not None and after_both.provider is MeetingSttProvider.LOCAL
    # `remote` never falls to the local engine, even with every provider excluded.
    assert (
        eng.resolve_engine(
            MeetingSttEnginePreference.REMOTE,
            exclude=frozenset({MeetingSttProvider.ELEVENLABS, MeetingSttProvider.OPENAI}),
        )
        is None
    )
    # `local` excluded → nothing left.
    assert (
        eng.resolve_engine(
            MeetingSttEnginePreference.LOCAL, exclude=frozenset({MeetingSttProvider.LOCAL})
        )
        is None
    )


class TestFishAudio:
    """Fish Audio joins the chain (ADR-345), after the engines already there."""

    def test_a_fish_key_alone_transcribes_a_meeting_on_the_pro_model(self) -> None:
        _keys(fishaudio="sk-fish")

        resolved = eng.resolve_engine(MeetingSttEnginePreference.AUTO)

        assert resolved is not None
        assert (resolved.provider, resolved.model) == (
            MeetingSttProvider.FISHAUDIO,
            FISHAUDIO_STT_MODEL_DEFAULT,
        )

    def test_the_pro_model_even_when_the_dictation_slot_names_the_short_one(self) -> None:
        """A meeting needs speaker turns and a long recording: only the pro model has them."""
        _keys(fishaudio="sk-fish")
        LLMConfigOverrideCache._overrides = {
            "voice_transcription": {"provider": "fishaudio", "model": "transcribe-1"}
        }

        resolved = eng.resolve_engine(MeetingSttEnginePreference.REMOTE)

        assert resolved is not None and resolved.model == FISHAUDIO_STT_MODEL_DEFAULT

    def test_the_engines_already_there_keep_their_place(self) -> None:
        _keys(fishaudio="sk-fish", openai="sk-y")

        resolved = eng.resolve_engine(MeetingSttEnginePreference.AUTO)

        assert resolved is not None and resolved.provider is MeetingSttProvider.OPENAI

    def test_its_kill_switch_skips_it(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _keys(fishaudio="sk-fish")
        monkeypatch.setattr(eng.settings, "fishaudio_stt_enabled", False)

        assert eng.resolve_engine(MeetingSttEnginePreference.REMOTE) is None


class TestOllama:
    """The instance's own server transcribes a meeting when the slot names it (ADR-267)."""

    @pytest.fixture(autouse=True)
    def _no_environment_address(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)

    def _slot(self) -> None:
        LLMConfigOverrideCache._overrides = {
            "voice_transcription": {"provider": "ollama", "model": "voxtral"}
        }

    def test_the_slots_server_transcribes_with_one_voice_at_no_cost(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.undo()  # the real cost door: a free engine has a price, zero
        monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
        LLMConfigOverrideCache._overrides = {}
        self._slot()
        _keys(ollama="http://ollama.test:11434")

        resolved = eng.resolve_engine(MeetingSttEnginePreference.AUTO)

        assert resolved is not None
        assert (resolved.provider, resolved.model) == (MeetingSttProvider.OLLAMA, "voxtral")
        assert resolved.api_key == "http://ollama.test:11434"
        # The server names no speaker, and bills nothing: zero, never « unknown ».
        assert resolved.diarized is False
        assert resolved.cost_per_hour_eur == 0.0

    def test_an_address_alone_never_makes_it_a_fallback(self) -> None:
        # Ollama is configured (for chat), the slot names ElevenLabs, which has no key:
        # its address says nothing of whether one of its models listens.
        _keys(ollama="http://ollama.test:11434", openai="sk-y")
        resolved = eng.resolve_engine(MeetingSttEnginePreference.AUTO)
        assert resolved is not None and resolved.provider is MeetingSttProvider.OPENAI

        _keys(ollama="http://ollama.test:11434")
        assert eng.resolve_engine(MeetingSttEnginePreference.REMOTE) is None

    def test_a_slot_naming_a_server_nobody_configured_moves_on(self) -> None:
        self._slot()
        _keys(openai="sk-y")
        resolved = eng.resolve_engine(MeetingSttEnginePreference.AUTO)
        assert resolved is not None and resolved.provider is MeetingSttProvider.OPENAI
