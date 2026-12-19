"""Write the Live door's recorded answers for the companion's host tests, from LIA's own models.

Run from the repository root with LIA's API environment:

    apps/api/.venv/Scripts/python devices/companion/tools/door_fixtures.py

Each file of ``devices/companion/tests/host/fixtures/door_*.json`` is an answer of the door built
by its response model and serialised as the API sends it (Starlette's ``JSONResponse``: UTF-8,
no spaces). A change to the door's answers changes these files when they are written again, and
the host tests (``test_door.c``) read the change. The values are synthetic: no real credential.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "devices" / "companion" / "tests" / "host" / "fixtures"
sys.path.insert(0, str(ROOT / "apps" / "api"))

from src.core.constants import EXTERNAL_ACCESS_AUDIO_DIRECT_CONTRACT  # noqa: E402
from src.domains.external_access.live_schemas import (  # noqa: E402
    DeviceActivity,
    DeviceLiveCredential,
    DeviceLiveEndResponse,
    DeviceLiveExtendResponse,
    DeviceLiveStartResponse,
    DeviceLiveToolResponse,
)
from src.domains.live.providers import device_wire_names  # noqa: E402
from src.domains.live.providers.fishaudio_live import SETUP_TOOL_TIMEOUT_KEY  # noqa: E402
from src.domains.live.schemas import LiveRates, LiveVendorBill  # noqa: E402

#: A Gemini Live setup as LIA renders it, shortened: kept and sent whole by the device, never
#: unescaped (the quote and the accented word prove the bytes are the API's own).
GEMINI_SETUP = {
    "model": "models/synthetic-live",
    "generationConfig": {"responseModalities": ["AUDIO"]},
    "systemInstruction": {"parts": [{"text": 'Tu es LIA. Dis « bonjour » et "rien" d\'autre.'}]},
    "tools": [{"functionDeclarations": [{"name": "get_events_tool", "parameters": {}}]}],
    "inputAudioTranscription": {},
    "outputAudioTranscription": {},
}

#: A Fish Audio Realtime setup (the socket names the model, ``session.update`` carries the rest).
REALTIME_SETUP = {
    "model": "realtime-1-mini",
    "session": {
        "type": "realtime",
        "instructions": "Tu es LIA.",
        "audio": {"input": {"format": {"type": "audio/pcm", "rate": 24000}}},
        "tools": [{"type": "function", "name": "get_events_tool", "parameters": {}}],
    },
}

#: An ElevenLabs agent's initiation frame, sent first as it is.
ELEVENLABS_SETUP = {
    "type": "conversation_initiation_client_data",
    "conversation_config_override": {"agent": {"prompt": {"prompt": "Tu es LIA."}}},
    "dynamic_variables": {},
}

#: A token-billed model's tariff (Gemini Live) and a duration-billed one's (Realtime).
TOKEN_RATES = LiveRates(
    pricing_unit="per_1m_tokens",
    input_unit_price=0.5,
    output_unit_price=2.0,
    audio_input_unit_price=3.0,
    audio_output_unit_price=12.0,
    video_input_unit_price=None,
    cached_input_unit_price=0.05,
    usd_eur_rate=0.92,
)
MINUTE_RATES = LiveRates(
    pricing_unit="per_audio_minute",
    input_unit_price=0.02,
    output_unit_price=0.0,
    audio_input_unit_price=None,
    audio_output_unit_price=None,
    video_input_unit_price=None,
    cached_input_unit_price=None,
    usd_eur_rate=0.92,
)

#: A Fish Audio session token as the vendor answers it, whole (synthetic values).
FISH_TOKEN = {
    "session_id": "ses_synthetic_0001",
    "transport": "livekit",
    "livekit_url": "wss://fish-agent-dn1z7qaf.livekit.cloud",
    # Opaque on purpose: the device never reads a token's shape, and a JWT-shaped value, fake or
    # not, is what the repository's secret scan (gitleaks' jwt rule) refuses to see pushed.
    "token": "lk-synthetic-room-grant",
    "expires_at": "2026-12-16T15:05:00Z",
}

ANSWERS = {
    "door_start": DeviceLiveStartResponse(
        connection="token",
        audio_transport="webrtc",
        credential=json.dumps(FISH_TOKEN),
        connect_within_seconds=299,
        setup={SETUP_TOOL_TIMEOUT_KEY: 25},
        session_id="0123456789abcdef0123456789abcdef",
        provider="fishaudio",
        wire="fishaudio-agent",
        expires_in_seconds=1799,
        session_max_minutes=30,
        extension_minutes=15,
        extension_prompt_seconds=60,
        turn_text_max_chars=4000,
        lookup_failed_line="Je n’arrive pas à joindre LIA pour l’instant.",
    ),
    "door_start_no_wait": DeviceLiveStartResponse(
        connection="token",
        audio_transport="websocket",
        credential="single-use-token",
        connect_within_seconds=59,
        setup=GEMINI_SETUP,
        session_id="fedcba9876543210fedcba9876543210",
        provider="gemini",
        wire="gemini-live",
        expires_in_seconds=600,
        session_max_minutes=0,
        extension_minutes=10,
        extension_prompt_seconds=30,
        turn_text_max_chars=4000,
        lookup_failed_line="I cannot reach LIA right now.",
        rates=TOKEN_RATES,
        session_budget_eur=1.5,
    ),
    "door_start_realtime": DeviceLiveStartResponse(
        connection="token",
        audio_transport="websocket",
        credential="ek-fish-synthetic-single-use",
        connect_within_seconds=59,
        setup=REALTIME_SETUP,
        session_id="aaaabbbbccccddddeeeeffff00001111",
        provider="fishaudio",
        wire="fishaudio-realtime",
        expires_in_seconds=1799,
        session_max_minutes=30,
        extension_minutes=15,
        extension_prompt_seconds=60,
        turn_text_max_chars=4000,
        lookup_failed_line="Je n’arrive pas à joindre LIA pour l’instant.",
        rates=MINUTE_RATES,
        session_budget_eur=None,
    ),
    "door_start_elevenlabs": DeviceLiveStartResponse(
        connection="token",
        audio_transport="websocket",
        credential=(
            "wss://api.elevenlabs.io/v1/convai/conversation?agent_id=agent_synthetic"
            "&conversation_signature=synthetic-signature"
        ),
        connect_within_seconds=59,
        setup=ELEVENLABS_SETUP,
        session_id="11112222333344445555666677778888",
        provider="elevenlabs",
        wire="elevenlabs-agent-ws",
        expires_in_seconds=1799,
        session_max_minutes=30,
        extension_minutes=15,
        extension_prompt_seconds=60,
        turn_text_max_chars=4000,
        lookup_failed_line="Je n’arrive pas à joindre LIA pour l’instant.",
    ),
    "door_credential": DeviceLiveCredential(
        connection="token",
        audio_transport="websocket",
        credential="fresh-single-use-token-2",
        connect_within_seconds=59,
        setup=GEMINI_SETUP,
    ),
    "door_tool": DeviceLiveToolResponse(
        text="Deux événements demain : « Dentiste » à 9 h, puis « Déjeuner ».\nRien d’autre.",
        ok=True,
        activity=DeviceActivity(family="reading", outcome="succeeded"),
    ),
    "door_tool_refused": DeviceLiveToolResponse(
        text="Je ne peux pas consulter cela.", ok=False, activity=None
    ),
    "door_tool_unknown_outcome": DeviceLiveToolResponse(
        text="Fait.", ok=True, activity=DeviceActivity(family="exploring", outcome=None)
    ),
    "door_extend": DeviceLiveExtendResponse(expires_in_seconds=899, credential=None),
    "door_extend_credential": DeviceLiveExtendResponse(
        expires_in_seconds=899,
        credential=DeviceLiveCredential(
            connection="token",
            audio_transport="websocket",
            credential="fresh-single-use-token",
            connect_within_seconds=59,
            setup={"model": "synthetic-live"},
        ),
    ),
    "door_end": DeviceLiveEndResponse(relay="scheduled", duration_seconds=42),
    "door_end_nothing": DeviceLiveEndResponse(relay=None, duration_seconds=0),
    "door_end_bill": DeviceLiveEndResponse(
        relay="scheduled",
        duration_seconds=90,
        vendor_bill=LiveVendorBill(provider="elevenlabs", cost_usd=0.12, credits=840),
    ),
}

#: ``/config`` as the device reads it: the door's contract among the page's features, a sibling
#: of other objects the device leaves alone (``api/v1/routes.get_client_config``).
CONFIG = {
    "config": {
        "sse": {"heartbeat_interval_seconds": 15},
        "features": {
            "theatre_enabled": False,
            "external_access_audio_direct_enabled": True,
            "external_access_audio_direct_contract": EXTERNAL_ACCESS_AUDIO_DIRECT_CONTRACT,
        },
    },
}


#: The wires a device may declare (``device_wire_names``): the firmware's names are held to them
#: (``test_wire_names.c``), so that none is one LIA ignores at the opening.
DEVICE_WIRES = {"device_wires": {"wires": sorted(device_wire_names())}}


def main() -> int:
    """Write every answer; print what was written."""
    FIXTURES.mkdir(parents=True, exist_ok=True)
    pages = {name: model.model_dump(mode="json") for name, model in ANSWERS.items()}
    pages.update(CONFIG)
    pages.update(DEVICE_WIRES)
    for name, page in pages.items():
        body = json.dumps(page, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        (FIXTURES / f"{name}.json").write_bytes(body.encode("utf-8"))
        print(f"{name}.json: {len(body.encode('utf-8'))} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
