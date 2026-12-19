"""The live providers LIA knows, by connector type and by model (ADR-299 spec A2, ADR-300).

ONE door from a connector and the model it opens to the provider that runs it
(:func:`live_provider_of`): a connector's models run on its own provider's wire, but
for the models it declares on another (:data:`MODEL_PROVIDERS` — the Fish Audio
connector's agents on LiveKit, its Realtime API model on a direct socket, owner
decision 2026-12-17). Nothing else reads :data:`PROVIDERS` (guarded).
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence

from src.core.constants import FISHAUDIO_REALTIME_MODELS
from src.domains.connectors.models import ConnectorType
from src.domains.live.providers.elevenlabs_live import ElevenLabsLiveProvider
from src.domains.live.providers.fishaudio_live import FishAudioLiveProvider
from src.domains.live.providers.fishaudio_realtime import FishAudioRealtimeProvider
from src.domains.live.providers.gemini import GeminiLiveProvider
from src.domains.live.providers.openai_live import OpenAiLiveProvider
from src.domains.live.providers.protocol import (
    ORDINARY_VOICE,
    AgentSyncing,
    AudioTransport,
    CredentialHolder,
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
from src.domains.live.schemas import LiveModel

PROVIDERS: dict[ConnectorType, LiveProvider] = {
    ConnectorType.GEMINI_LIVE: GeminiLiveProvider(),
    ConnectorType.GPT_LIVE: OpenAiLiveProvider(),
    ConnectorType.ELEVENLABS_LIVE: ElevenLabsLiveProvider(),
    ConnectorType.FISHAUDIO_LIVE: FishAudioLiveProvider(),
}

_FISHAUDIO_REALTIME = FishAudioRealtimeProvider()
#: The models a connector opens on ANOTHER wire than its own provider's, each with the
#: provider that runs it. Declared, never inferred from a model's name: the Fish Audio
#: connector's agents keep their LiveKit wire, billed by the vendor; its Realtime API
#: model is opened by the browser with a single-use token and priced by the tariff
#: table (ADR-300 amendment 2026-12-17).
MODEL_PROVIDERS: dict[ConnectorType, dict[str, LiveProvider]] = {
    ConnectorType.FISHAUDIO_LIVE: dict.fromkeys(FISHAUDIO_REALTIME_MODELS, _FISHAUDIO_REALTIME),
}
#: The provider whose voices a connector offers, where its own provider's models take
#: none: a Fish Audio agent speaks the voice set on the vendor's portal.
_VOICES_FROM: dict[ConnectorType, LiveProvider] = {
    ConnectorType.FISHAUDIO_LIVE: _FISHAUDIO_REALTIME,
}


def live_connector_types() -> tuple[ConnectorType, ...]:
    """The connector types of the live category, in the providers' order."""
    return tuple(PROVIDERS)


def connector_provider(connector_type: ConnectorType) -> LiveProvider:
    """A connector's own provider: its id on the wire, its brand, its default model."""
    return PROVIDERS[connector_type]


def live_provider_of(connector_type: ConnectorType, model: str) -> LiveProvider:
    """THE provider that runs ``model`` on a connector of ``connector_type``.

    Every reader of a session's wire (its connection, its billing, its agent, its
    voices) goes through here with the session's model: a connector may open a model
    on another wire than its own (:data:`MODEL_PROVIDERS`).
    """
    return MODEL_PROVIDERS.get(connector_type, {}).get(model) or PROVIDERS[connector_type]


def connector_wires(connector_type: ConnectorType) -> tuple[LiveProvider, ...]:
    """Every provider a connector's models run on: its own first, each once."""
    return _wires(PROVIDERS[connector_type], connector_type)


def _wires(own: LiveProvider, connector_type: ConnectorType) -> tuple[LiveProvider, ...]:
    """A connector's own provider, then the providers of its models declared on another wire."""
    others = dict.fromkeys(MODEL_PROVIDERS.get(connector_type, {}).values())
    return (own, *(provider for provider in others if provider is not own))


def voices_provider_of(connector_type: ConnectorType) -> LiveProvider:
    """The provider whose voices a connector offers (its own, unless declared otherwise)."""
    return _VOICES_FROM.get(connector_type) or PROVIDERS[connector_type]


def all_providers() -> tuple[LiveProvider, ...]:
    """Every provider of every wire, each once (the boot's completeness asserts read them)."""
    return tuple(
        dict.fromkeys(
            provider
            for connector_type, own in PROVIDERS.items()
            for provider in _wires(own, connector_type)
        )
    )


async def connector_models(own: LiveProvider, api_key: str) -> list[LiveModel]:
    """Every model a connector's key opens, across its wires, its own provider's first.

    Args:
        own: The connector's own provider (:func:`connector_provider`, or the one a
            key is being discovered for).
        api_key: The key the models are listed on.

    The wires are asked side by side; a wire's own refusal is its own (the extra
    wires never raise: a key that cannot open them lists none).
    """
    async with asyncio.TaskGroup() as group:
        tasks = [
            group.create_task(provider.list_models(api_key))
            for provider in _wires(own, own.connector_type)
        ]
    return [model for task in tasks for model in task.result()]


def provider_by_id(provider_id: str, model: str | None = None) -> LiveProvider | None:
    """The provider the wire names (``gemini`` …) — and, given a model, the one that runs it."""
    own = next((p for p in PROVIDERS.values() if p.provider_id == provider_id), None)
    if own is None or model is None:
        return own
    return MODEL_PROVIDERS.get(own.connector_type, {}).get(model) or own


def device_wire_names() -> frozenset[str]:
    """The wires a device may declare it speaks: those of a token connection.

    A device joins with what its opening answers; an offer connection (GPT-Live) is
    exchanged by LIA on the person's key, so its wire is no device's.
    """
    return frozenset(
        name
        for provider in all_providers()
        if provider.connection == "token"
        for name in provider.wires.values()
    )


def device_transport(provider: LiveProvider, device_wires: Sequence[str]) -> AudioTransport | None:
    """The transport a device opens ``provider`` on: the first wire of ITS list the provider speaks.

    The device's order decides between two wires the provider speaks (ElevenLabs: a socket and
    a LiveKit room); None when the provider speaks none of them.
    """
    spoken = {name: transport for transport, name in provider.wires.items()}
    return next((spoken[name] for name in device_wires if name in spoken), None)


def wire_name(provider_id: str, model: str, transport: AudioTransport) -> str | None:
    """The declared name of the wire a session of ``model`` runs on, over ``transport``."""
    provider = provider_by_id(provider_id, model)
    return None if provider is None else provider.wires.get(transport)


__all__ = [
    "MODEL_PROVIDERS",
    "ORDINARY_VOICE",
    "PROVIDERS",
    "AgentSyncing",
    "all_providers",
    "connector_models",
    "connector_provider",
    "connector_wires",
    "device_transport",
    "device_wire_names",
    "live_connector_types",
    "live_provider_of",
    "voices_provider_of",
    "AudioTransport",
    "CredentialHolder",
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
    "wire_name",
]
