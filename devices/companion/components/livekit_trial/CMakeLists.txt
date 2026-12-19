# The voice's measurements on the device (plan T9), behind switches off by default.
# Temporary: the voice's own component replaces it in T10.
idf_component_register(
    SRCS "src/aec_probe.c" "src/audio_probe.c" "src/join.c" "src/load_probe.c"
    INCLUDE_DIRS "include"
    PRIV_REQUIRES app_config board lia_client livekit esp_capture av_render esp_audio_codec
                  esp-sr esp_driver_gpio esp_timer esp_wifi json_lite voice_link display_out sys
)
