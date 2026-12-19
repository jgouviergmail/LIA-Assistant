# The listening: the BOOT button, LIA's door, the voice link and the screen. src/ is portable (the
# lifecycle, the refusals' notices, the eyes' states, the lookups' families, the meter, the status
# card's last session) and runs in the host tests; port/ is the ESP-IDF side, the application's
# task.
idf_component_register(
    SRCS "src/listening.c" "src/refusals.c" "src/eye_mapping.c" "src/lookup_families.c"
         "src/meter.c" "src/last_session.c" "port/companion_app.c"
    INCLUDE_DIRS "include"
    REQUIRES lia_client eyes_core texts voice_link
    PRIV_REQUIRES app_config display_out net esp_timer sys
)
