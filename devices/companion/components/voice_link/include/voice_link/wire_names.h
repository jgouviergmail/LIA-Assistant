/*
 * voice_link - the names of the wires the voice link speaks: LIA's own (`LiveProvider.wires`,
 * design 2026-12-17), declared at the opening and answered with the session. Each is held to the
 * list LIA writes (tests/host/test_wire_names.c, fixtures/device_wires.json).
 */
#pragma once

#define VOICE_WIRE_NAME_FISH_AGENT "fishaudio-agent"
#define VOICE_WIRE_NAME_FISH_REALTIME "fishaudio-realtime"
#define VOICE_WIRE_NAME_GEMINI "gemini-live"
#define VOICE_WIRE_NAME_ELEVENLABS "elevenlabs-agent-ws"
