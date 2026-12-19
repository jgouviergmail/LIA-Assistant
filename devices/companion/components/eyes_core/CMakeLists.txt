# Portable eye engine: no dependency on ESP-IDF beyond this file, the same sources build for the
# host tests and the browser simulator. Single-precision floats only (the ESP32-S3 has no double
# FPU). app_config brings config/constants.h, where the engine's defaults live.
idf_component_register(
    SRCS "src/spring.c" "src/shape.c" "src/outline.c" "src/raster.c" "src/sprite.c" "src/rng.c"
         "src/expr_table.c" "src/scenes.c" "src/mood.c" "src/react.c" "src/acting.c"
         "src/stage.c" "src/director.c" "src/eyes.c"
    INCLUDE_DIRS "include"
    PRIV_INCLUDE_DIRS "src"
    PRIV_REQUIRES app_config
)
target_compile_options(${COMPONENT_LIB} PRIVATE
    -Wdouble-promotion -Wfloat-conversion -fsingle-precision-constant)
