# The voice link: the person's Live direct session with the agent, in its LiveKit room. src/ is
# portable (the agent's words, the conversation's transcript, the feeding's pace, how much of the
# voice is taken ahead, the turns of a half-duplex conversation, what a voice asks of the network)
# and runs in the host tests; port/ is the ESP-IDF side (the media made once: the microphone's
# capture source and the speaker's renderer; the link's task).
idf_component_register(
    SRCS "src/fish_protocol.c" "src/transcript.c" "src/feed_pace.c" "src/turn_gate.c"
         "src/base64.c" "src/voice_turns.c" "src/ws_frames.c" "src/realtime_protocol.c"
         "src/gemini_protocol.c" "src/elevenlabs_protocol.c" "src/ws_framing.c" "src/ws_close.c"
         "src/pcm_level.c" "src/read_ahead.c" "src/voice_need.c"
         "port/front_end.c" "port/voice_capture.c" "port/voice_speaker.c" "port/voice_media.c"
         "port/voice_link.c"
         "port/wire_fish_agent.c" "port/wire_ws.c" "port/voice_socket.c" "port/voice_player.c"
         "port/voice_pump.c"
         "port/peer_guard.c"
    INCLUDE_DIRS "include"
    REQUIRES app_config esp_capture av_render board json_lite
    PRIV_REQUIRES esp-sr esp_timer livekit media_lib_sal esp_audio_codec sys
                  esp-tls lwip esp_audio_effects esp_ringbuf mbedtls
)

# The SDK opens the agent's stream on the renderer through this one call: voice_media.c decodes
# it at the speaker's rate (voice_media.h, VOICE_DECODE_AT_SPEAKER_RATE).
target_link_libraries(${COMPONENT_LIB} INTERFACE "-Wl,--wrap=av_render_add_audio_stream")
# The SDK's pipeline opens the microphone's encoder through this one call, with the library's
# defaults: voice_media.c opens it in the mode that costs a third (VOICE_ENCODER_LOW_DELAY).
target_link_libraries(${COMPONENT_LIB} INTERFACE "-Wl,--wrap=esp_audio_enc_open")
# The SDK may free a peer whose task still runs: peer_guard.c stops it first.
target_link_libraries(${COMPONENT_LIB} INTERFACE "-Wl,--wrap=peer_destroy")
# Nothing calls into peer_guard.c by name: the wrap is reached through the linker only, so the
# object must be kept (an archive member nobody references would be left out).
target_link_libraries(${COMPONENT_LIB} INTERFACE "-Wl,-u,__wrap_peer_destroy")
