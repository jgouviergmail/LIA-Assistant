"""A Live wire is declared once, by the provider that speaks it (design 2026-12-17 § 3.1).

A device declares the wires its firmware speaks and the device door answers the one it opened:
the names are a contract with firmware in the field, so each is declared beside its provider's
transports, never inferred from a (provider, transport) pair that is unique only by coincidence
of today's catalogue (the Fish Audio connector already opens two wires).
"""

from __future__ import annotations

import re

import pytest

from src.core.constants import FISHAUDIO_REALTIME_MODELS
from src.domains.live.providers import (
    LiveProvider,
    all_providers,
    device_transport,
    device_wire_names,
    wire_name,
)
from src.domains.live.providers.elevenlabs_live import ElevenLabsLiveProvider
from src.domains.live.providers.fishaudio_live import FishAudioLiveProvider
from src.domains.live.providers.fishaudio_realtime import FishAudioRealtimeProvider
from src.domains.live.providers.gemini import GeminiLiveProvider
from src.domains.live.providers.openai_live import OpenAiLiveProvider

pytestmark = pytest.mark.unit

_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_REALTIME = next(iter(FISHAUDIO_REALTIME_MODELS))


def _provider(kind: type) -> LiveProvider:
    return next(provider for provider in all_providers() if isinstance(provider, kind))


def test_every_provider_names_each_of_its_audio_transports_and_nothing_else() -> None:
    for provider in all_providers():
        assert set(provider.wires) == set(provider.audio_transports), provider.provider_id


def test_a_wire_name_is_well_formed_and_names_one_wire_of_one_provider() -> None:
    names = [name for provider in all_providers() for name in provider.wires.values()]
    assert len(names) == len(set(names))
    assert all(_NAME.fullmatch(name) for name in names)


def test_the_wire_names_are_the_firmwares_contract() -> None:
    # Renaming one strands every device in the field that declares it: a change here is a
    # change of the device door's contract (ADR-424), never a refactoring.
    assert dict(_provider(FishAudioLiveProvider).wires) == {"webrtc": "fishaudio-agent"}
    assert dict(_provider(FishAudioRealtimeProvider).wires) == {"websocket": "fishaudio-realtime"}
    assert dict(_provider(GeminiLiveProvider).wires) == {"websocket": "gemini-live"}
    assert dict(_provider(ElevenLabsLiveProvider).wires) == {
        "websocket": "elevenlabs-agent-ws",
        "webrtc": "elevenlabs-agent-rtc",
    }
    assert dict(_provider(OpenAiLiveProvider).wires) == {"webrtc": "openai-live-rtc"}


def test_a_device_may_declare_the_wires_of_a_token_connection_alone() -> None:
    # GPT-Live is joined through an offer LIA exchanges on the person's key: a device is never
    # handed one, so its wire is no name a device may declare.
    assert device_wire_names() == frozenset(
        name
        for provider in all_providers()
        if provider.connection == "token"
        for name in provider.wires.values()
    )
    assert "openai-live-rtc" not in device_wire_names()


@pytest.mark.parametrize(
    ("kind", "declared", "served"),
    [
        (FishAudioLiveProvider, ("fishaudio-realtime", "fishaudio-agent"), "webrtc"),
        (FishAudioRealtimeProvider, ("fishaudio-agent",), None),
        (FishAudioRealtimeProvider, ("fishaudio-agent", "fishaudio-realtime"), "websocket"),
        (GeminiLiveProvider, ("gemini-live",), "websocket"),
        (GeminiLiveProvider, ("fishaudio-agent", "elevenlabs-agent-ws"), None),
        (ElevenLabsLiveProvider, ("elevenlabs-agent-ws",), "websocket"),
        # The device's order decides between two wires the provider speaks, not the provider's.
        (ElevenLabsLiveProvider, ("elevenlabs-agent-rtc", "elevenlabs-agent-ws"), "webrtc"),
        (ElevenLabsLiveProvider, (), None),
    ],
)
def test_a_device_is_served_the_first_wire_of_its_list_the_model_runs_on(
    kind: type, declared: tuple[str, ...], served: str | None
) -> None:
    assert device_transport(_provider(kind), declared) == served


def test_the_wire_a_session_runs_on_is_named_from_its_provider_model_and_transport() -> None:
    assert wire_name("fishaudio", _REALTIME, "websocket") == "fishaudio-realtime"
    assert wire_name("fishaudio", "an-agent-id", "webrtc") == "fishaudio-agent"
    assert wire_name("gemini", "any-model", "websocket") == "gemini-live"
    assert wire_name("elevenlabs", "an-agent-id", "webrtc") == "elevenlabs-agent-rtc"
    # A transport the provider does not speak, or a provider nobody knows, names nothing.
    assert wire_name("gemini", "any-model", "webrtc") is None
    assert wire_name("nobody", "any-model", "websocket") is None
