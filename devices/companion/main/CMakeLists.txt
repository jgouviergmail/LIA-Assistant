idf_component_register(
    SRCS "app_main.c"
    INCLUDE_DIRS "."
    PRIV_REQUIRES board app_config display_out eyes_core inputs lia_client livekit_trial net sys
                  texts voice_link companion_app esp_app_format esp_timer espcoredump
)
