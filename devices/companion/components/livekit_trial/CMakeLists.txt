# The voice's measurements on the device (plan T9), behind switches off by default.
# Temporary: the voice's own component replaces it in T10. portable/ is pure (what a bench reads
# its figures off, the bench's voice) and runs in the host tests; src/ is the ESP-IDF side.
idf_component_register(
    SRCS "src/aec_cost_probe.c" "src/aec_probe.c" "src/afe_cost_probe.c" "src/audio_probe.c"
         "src/capture_cycle_probe.c" "src/front_end_compare_probe.c"
         "src/echo_bench.c" "src/join.c" "src/load_probe.c" "src/opus_cost_probe.c"
         "portable/frame_places.c" "portable/sound_meter.c" "portable/voice_like.c"
    INCLUDE_DIRS "include"
    PRIV_REQUIRES app_config board lia_client livekit esp_capture av_render esp_audio_codec
                  esp-sr esp_driver_gpio esp_timer esp_wifi json_lite voice_link display_out sys
)
