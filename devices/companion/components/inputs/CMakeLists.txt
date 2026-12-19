# What the person does to the device: touch gestures, motions, turns, buttons. src/ is portable
# (the recognizers, fed with dated readings) and runs in the host tests; port/ is the ESP-IDF
# side, the task that reads the sensors. Single-precision floats only (the ESP32-S3 has no double
# FPU).
idf_component_register(
    SRCS "src/inputs.c" "src/gesture.c" "src/motion.c" "src/rotation.c" "src/buttons.c"
         "src/jolt.c" "src/knock.c" "port/sense.c"
    INCLUDE_DIRS "include"
    PRIV_REQUIRES app_config board esp_timer esp_system
)
set_source_files_properties(src/inputs.c src/gesture.c src/motion.c src/rotation.c src/buttons.c
    src/jolt.c src/knock.c
    PROPERTIES COMPILE_OPTIONS "-Wdouble-promotion;-Wfloat-conversion;-fsingle-precision-constant")
