# LIA's Live door: the device's key opens the person's Live direct session (ADR-424). src/ is
# portable (the door's words, the queue of what waits, the end still owed for a session left open)
# and runs in the host tests; port/ is the ESP-IDF side, the door's task.
idf_component_register(
    SRCS "src/door.c" "src/door_orphan.c" "src/door_queue.c" "port/lia_client.c"
    INCLUDE_DIRS "include"
    REQUIRES app_config net
    PRIV_REQUIRES esp_timer json_lite sys
)
