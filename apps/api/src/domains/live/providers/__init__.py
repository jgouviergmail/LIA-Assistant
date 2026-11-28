"""The live providers LIA knows, by connector type (ADR-299, spec A2)."""

from __future__ import annotations

from src.domains.connectors.models import ConnectorType
from src.domains.live.providers.elevenlabs_live import ElevenLabsLiveProvider
from src.domains.live.providers.fishaudio_live import FishAudioLiveProvider
from src.domains.live.providers.gemini import GeminiLiveProvider
from src.domains.live.providers.openai_live import OpenAiLiveProvider
from src.domains.live.providers.protocol import (
    ORDINARY_VOICE,
    AgentSyncing,
    AudioTransport,
    IsolatedAgents,
    LanguageVoice,
    LanguageVoices,
    LiveAgentGone,
    LiveAgentNotReady,
    LiveBilling,
    LiveCredential,
    LiveProvider,
    LiveSetupInputs,
    OfferExchanging,
    VendorBilling,
    VoiceLanguageBinding,
    served_audio_transport,
    setup_inputs_from_dict,
    setup_inputs_to_dict,
)

PROVIDERS: dict[ConnectorType, LiveProvider] = {
    ConnectorType.GEMINI_LIVE: GeminiLiveProvider(),
    ConnectorType.GPT_LIVE: OpenAiLiveProvider(),
    ConnectorType.ELEVENLABS_LIVE: ElevenLabsLiveProvider(),
    ConnectorType.FISHAUDIO_LIVE: FishAudioLiveProvider(),
}


def provider_by_id(provider_id: str) -> LiveProvider | None:
    """The provider the wire names (``gemini`` …), or None."""
    return next((p for p in PROVIDERS.values() if p.provider_id == provider_id), None)


__all__ = [
    "ORDINARY_VOICE",
    "PROVIDERS",
    "AgentSyncing",
    "AudioTransport",
    "IsolatedAgents",
    "LanguageVoice",
    "LanguageVoices",
    "VoiceLanguageBinding",
    "LiveAgentGone",
    "LiveAgentNotReady",
    "LiveBilling",
    "LiveCredential",
    "LiveProvider",
    "LiveSetupInputs",
    "OfferExchanging",
    "provider_by_id",
    "served_audio_transport",
    "setup_inputs_from_dict",
    "VendorBilling",
    "setup_inputs_to_dict",
]
